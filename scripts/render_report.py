"""Create an offline annual report without changing the skill or an existing plan."""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = '<script id="report-data" type="application/json">'
template = (ROOT / 'assets' / 'report.html').read_text(encoding='utf-8')
start, record = template.split(MARKER, 1)
example, end = record.split('</script>', 1)
example = json.loads(example)


def validate(data, model, name='plan'):
    if type(data) is not type(model):
        raise ValueError(name + ' 类型不符')
    if isinstance(model, dict):
        if data.keys() != model.keys():
            raise ValueError(name + ' 请检查以下字段 ' + ', '.join(sorted(data.keys() ^ model.keys())))
        for k in model:
            validate(data[k], model[k], name + '.' + k)
    elif isinstance(model, list):
        if name == 'plan.stages':
            if not 1 <= len(data) <= 4:
                raise ValueError('保留 1 到 4 个关键阶段。更多小阶段先和本人商量如何归并。')
            for i, row in enumerate(data):
                validate(row, model[0], name + '[' + str(i) + ']')
        elif len(data) != len(model):
            raise ValueError(name + ' 需要 ' + str(len(model)) + ' 项')
        else:
            for i, value in enumerate(data):
                validate(value, model[i], name + '[' + str(i) + ']')
    elif isinstance(data, str) and not data.strip() and name != 'plan.theme' and not name.startswith('progress.notes['):
        raise ValueError(name + ' 缺少内容，请按实际情况填入待定或待观察')


def plan_key(data):
    # Same identifier as the game's local progress export. Changing theme keeps the save.
    raw = json.dumps(dict(data, theme=''), ensure_ascii=False, separators=(',', ':'))
    value = 1
    for ch in raw:
        code = ord(ch)
        if code > 0xffff:
            code = 0xd800 + ((code - 0x10000) >> 10)
        value = (31 * value + code) & 0xffffffff
    digits = ''
    while value:
        value, k = divmod(value, 36)
        digits = '0123456789abcdefghijklmnopqrstuvwxyz'[k] + digits
    return 'birdie-2p-' + (digits or '0')


def current(data, args):
    n = len(data['stages'])
    key = plan_key(data)
    s = dict(id=key, step=0, done=[False]*n, notes=['']*n, **{'pass':[False]*n})
    if args.progress:
        x = json.loads(args.progress.read_text(encoding='utf-8-sig'))
        validate(x, s, 'progress')
        if (x['id'] != key or not 0 <= x['step'] < n
                or any(len(v.encode('utf-16-le')) > 160 for v in x['notes'])
                or any(p and not note.strip() for p, note in zip(x['pass'], x['notes']))):
            raise ValueError('请选择同一份计划的有效进度备份')
        s = x
    if args.stage is not None:
        if not 1 <= args.stage <= n:
            raise ValueError('阶段编号超出本次计划的范围')
        s['step'] = args.stage - 1
    return s


def text_map(d, s):
    theme = {'A':'山野列车', 'B':'植物手记', 'C':'深海潜航', 'D':'锻造工坊', '':'主题待选'}
    def plain(v):
        return re.sub(r'([\\`*_{}\[\]()#<>|~!])', r'\\\1', ' '.join(v.split()))
    i = s['step']
    row = d['stages'][i]
    lines = [
        f"## 1 / 2　{plain(d['year'])} · {plain(''.join(d['title']))}",
        ' · '.join([plain(d['player']), theme[d['theme']], '草案' if d['draft'] else '年度地图']),
        '**目标**　'+plain(d['goal']), '**起点**　'+plain(d['baseline']),
        '**想过的日子**　'+plain(d['meaning']), '**关键发现**　'+plain(d['lesson']),
        '**成长路线**']
    for j, stage in enumerate(d['stages']):
        label = ('　当前' if i == j else '') + ('　已过关' if s['pass'][j] else '')
        lines.append(f"{j+1}. **{plain(stage['name'])}**{label}　{plain(stage['pass'])}")
    lines += ['---', f"## 2 / 2　现在先做一件事 · {plain(row['name'])}",
              ('- [x] ' if s['done'][i] else '- [ ] ')+plain(row['action']),
              '**动作完成标志**　'+plain(row['proof']), '**过关条件**　'+plain(row['pass']),
              '**遇阻时**　'+plain(row['retry']), '**何时回看**　'+plain(row['review']),
              '**要守住的底线**　'+plain(d['boundary']), '**我的记录**　'+(plain(s['notes'][i]) or '________'),
              '**本人确认**　'+('已过关' if s['pass'][i] else '待确认')]
    return '\n\n'.join(lines)+'\n'


# Optional local renderer. Input is data inside the shipped HTML template, never code.
BROWSER = r"""
const fs = require('fs'), {chromium} = require('playwright');
const [src, format, dir] = process.argv.slice(1);
(async()=>{
  const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
    ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
     '/usr/bin/chromium','/usr/bin/google-chrome','/usr/bin/chromium-browser'].find(x=>fs.existsSync(x));
  const browser = await chromium.launch({headless:true,executablePath,
    args:['--disable-background-networking','--disable-extensions','--disable-component-update','--disable-sync']});
  try{
    const page = await browser.newPage({offline:true, viewport:{width:1040,height:1200},
      deviceScaleFactor:2, reducedMotion:'reduce'});
    page.setDefaultTimeout(8500);
    await page.emulateMedia({media:'print'});
    await page.setContent(fs.readFileSync(src,'utf8'));
    await page.locator('#now #evidence').waitFor({state:'attached'});
    await page.evaluate(async()=>{
      await document.fonts.ready;
      await Promise.all([...document.images].map(img=>img.decode()));
      const pages = [...document.querySelectorAll('article')];
      if(pages.length!==2 || pages.some(p=>p.offsetHeight>1120 || p.scrollHeight>1121 ||
        p.scrollWidth>821 || !p.innerText.trim())) throw Error('size');
    });
    if(format === 'pdf'){
      await page.pdf({path:dir+'/map.pdf',preferCSSPageSize:true,printBackground:true});
    }else{
      for(let i=0;i<2;i++)await page.locator('article').nth(i).screenshot({
        path:dir+'/map-'+(i+1)+'.png', animations:'disabled'});
    }
  }finally{await browser.close()}
})().catch(()=>{process.exitCode=1});
"""


def static_files(html, fmt):
    if not shutil.which('node'):
        raise ValueError('缺少本地 Node.js，无法渲染静态版')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'map.html'
        path.write_text(html, encoding='utf-8')
        try:
            subprocess.run(['node', '-e', BROWSER, str(path), fmt, tmp],
                           capture_output=True, check=True, timeout=45, cwd=ROOT)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('无法渲染，请检查本地 Playwright、Chromium 和两页排版') from exc
        if fmt == 'pdf':
            pdf = path.with_suffix('.pdf').read_bytes()
            if not pdf.startswith(b'%PDF') or len(re.findall(rb'/Type\s*/Page\b',pdf)) != 2:
                raise ValueError('未得到两页 PDF')
            return [pdf]
        images = [(Path(tmp) / ('map-%d.png' % i)).read_bytes() for i in [1,2]]
        if not all(img.startswith(b'\x89PNG\r\n\x1a\n') for img in images):
            raise ValueError('图片导出不完整')
        return images


def deliver(data, args, target):
    state = current(data, args)
    def safe(obj):
        return json.dumps(obj, ensure_ascii=False, indent=2).replace('<', r'\u003c')
    html = start + MARKER + safe(data) + '</script>' + end
    if args.progress or args.stage:
        html = html.replace('id="initial-progress" type="application/json">null</script>',
                            'id="initial-progress" type="application/json">'+safe(state)+'</script>', 1)
    fmt = target.suffix[1:].lower()
    if fmt == 'html':
        parts = [html.encode('utf-8')]
    elif fmt == 'md':
        parts = [text_map(data, state).encode('utf-8')]
    elif fmt in ('pdf', 'png', 'auto'):
        if fmt != 'auto' and not data['theme']:
            raise ValueError('静态报告需先选择主题 A、B、C 或 D')
        if fmt == 'auto':
            if data['theme']:
                try:
                    parts = static_files(html, 'pdf')
                    target = target.with_suffix('.pdf')
                except ValueError as err:
                    print(str(err)+'，改为两段文字。', file=sys.stderr)
                    target = target.with_suffix('.md')
                    parts = [text_map(data, state).encode('utf-8')]
            else:
                print('主题待选，先交付文字。', file=sys.stderr)
                target = target.with_suffix('.md')
                parts = [text_map(data, state).encode('utf-8')]
        else:
            parts = static_files(html, fmt)
    else:
        raise ValueError('输出扩展名应为 .html、.pdf、.png、.md 或 .auto')
    files = [target] if len(parts)==1 else [target.with_name(target.stem+f'-{i}.png') for i in [1,2]]
    if any(f.exists() or f.is_symlink() for f in files):
        raise ValueError('输出已存在，请选用新文件名')
    for path, blob in zip(files, parts):
        with path.open('xb') as out:
            out.write(blob)
        print(path)


def main():
    parser = argparse.ArgumentParser(description='根据本地 JSON 生成四主题报告，保留原文件。')
    parser.add_argument('--example', action='store_true', help='输出示例 JSON 至标准输出')
    parser.add_argument('data', nargs='?', type=Path)
    parser.add_argument('output', nargs='?', type=Path)
    parser.add_argument('--theme', choices=list('ABCD') + ['choose'])
    parser.add_argument('--stage', type=int, help='当前关，从 1 开始编号')
    parser.add_argument('--progress', type=Path, help='同一份年度地图导出的进度 JSON')
    args = parser.parse_args()
    if args.example:
        print(json.dumps(example, ensure_ascii=False, indent=2))
        return
    if not args.data or not args.output:
        parser.error('需要输入 JSON 和新文件路径（.html / .pdf / .png / .md / .auto）')
    try:
        data = json.loads(args.data.read_text(encoding='utf-8-sig'))
        validate(data, example)
        data = {k: data[k] for k in example}
        data['stages'] = [{k: row[k] for k in example['stages'][0]} for row in data['stages']]
        if args.theme:
            data['theme'] = '' if args.theme == 'choose' else args.theme
        if data['theme'] not in ('', 'A', 'B', 'C', 'D'):
            parser.error('主题只能为 A、B、C、D 或空字符串')
        limits = {'goal': 30, 'baseline': 30, 'meaning': 42, 'lesson': 45, 'boundary': 34}
        short = {'name': 7, 'pass': 36, 'action': 28, 'proof': 38, 'retry': 38, 'review': 36}
        if any(len(t) > 7 for t in data['title']):
            parser.error('两行标题各不超过 7 个字符')
        for group, rules in [(data, limits)] + [(s, short) for s in data['stages']]:
            for field, limit in rules.items():
                if len(group[field]) > limit:
                    parser.error(f'{field} 请精简到 {limit} 个字符以内')
        if args.output.is_symlink():
            parser.error('请使用新文件路径')
        target = args.output.resolve()
        if ROOT == target.parent or ROOT in target.parents:
            parser.error('请把个人版保存在 Skill 文件夹之外')
        deliver(data, args, target)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
