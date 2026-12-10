"""분해실 주간 개선: 일주일에 한 번 GPT(Codex CLI)가 분해실을 써 보고 한 가지를 고쳐요.

run.py가 매일 돌 때 마지막 개선에서 7일이 지났으면 먼저 실행해요. PC가 꺼져 있던 날은 다음에 켠 날로 밀려요.
GPT는 저장소가 아니라 복사본만 고치고, 검사와 두 번째 GPT의 검토를 모두 통과한 것만 올려요. 하나라도 걸리면 사이트는 그대로예요.

사용: python tools/auto/run.py --improve          지금 한 번 실행
      python tools/auto/run.py --improve --dry    고치고 검사까지만, 올리지 않기
"""
import datetime, difflib, functools, http.server, json, os, re, shutil, subprocess, threading
from urllib.parse import unquote, urlparse

EVERY = 7       # 며칠마다
TRIES = 3       # 한 주에 시도하는 날 수. 다 실패하면 다음 주로 넘겨요
ALLOWED = ('index.html', 'lab/lab.js', 'lab/lab.css')
COPY = ('index.html', 'lab', 'analyses', 'cases', 'assets/brand')
MAX_LINES, MAX_CHARS = 240, 24000  # 추가 + 삭제
FOCUS = [
    ('처음 10초', '처음 온 사람이 여기가 무엇이고 무엇부터 누를지 바로 아는가. 첫 화면에서 작품으로 들어가고 싶어지는가.'),
    ('순서', '작품 화면에서 장면을 넘기는 재미. 몰입 곡선과 장면 사진이 "왜 빠져드는지"를 보여 주는가.'),
    ('문법', '문법 카드가 한눈에 읽히고, 어느 장면에서 나온 규칙인지 와닿고, 내 작품에 쓰고 싶어지는가.'),
    ('조립대', '고른 문법이 쓸모 있는 주문서가 되는가. 처음 와도 막히지 않고, AI에 붙여 넣으면 바로 통하는가.'),
    ('휴대폰', '휴대폰 한 손으로 쓸 때 막히거나 안 읽히거나 누르기 어려운 곳.'),
    ('다시 오기', '두 번째 방문. 보던 곳, 담은 것, 다음에 할 일이 자연스럽게 이어지는가.'),
]
SCREENS = [('home', '#/'), ('work', '#/w/habitica'), ('work-crack', '#/w/crack'), ('work-polish', '#/w/polish'), ('grammar', '#/grammar'), ('bench', '#/bench')]
VIEWS = [('phone', 390, 844), ('desktop', 1280, 900)]
R = None  # run.py 모듈


# ---------- 화면 검사 ----------
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def audit(root, shots):
    """실제 브라우저로 모든 화면을 열고 핵심 흐름을 눌러 봐요. (문제 목록, 개수)를 돌려줘요."""
    from playwright.sync_api import sync_playwright
    os.makedirs(shots, exist_ok=True)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/' % srv.server_port
    bad, count = [], {}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel='chrome')
            try:
                for scheme in ('light', 'dark'):
                    for view, w, h in VIEWS:
                        if scheme == 'dark' and view == 'desktop':
                            continue
                        ctx = b.new_context(viewport={'width': w, 'height': h}, color_scheme=scheme, locale='ko-KR', reduced_motion='reduce')
                        pg = ctx.new_page()
                        pg.set_default_timeout(10000)
                        tag = view + ('-dark' if scheme == 'dark' else '')
                        here = [tag]
                        pg.on('pageerror', lambda e: bad.append('%s: 스크립트 오류 %s' % (here[0], e)))
                        pg.on('response', lambda r: r.status >= 400 and r.url.startswith(base) and bad.append('%s: %s %s' % (here[0], r.status, r.url[len(base):])))
                        try:
                            screens(pg, base, root, tag, here, shots, bad, count)
                        except Exception as e:
                            bad.append('%s: 흐름이 막혔어요. %s' % (here[0], str(e).splitlines()[0]))
                        ctx.close()
            finally:
                b.close()
    finally:
        srv.shutdown()
        srv.server_close()
    return list(dict.fromkeys(bad)), count


def screens(pg, base, root, tag, here, shots, bad, count):
    def shot(name):
        here[0] = '%s/%s' % (tag, name)
        pg.wait_for_selector('#app h1')
        pg.wait_for_load_state('networkidle')
        pg.evaluate('document.fonts.ready.then(() => 1)')
        if pg.get_by_text('불러오지 못했어요').count():
            bad.append(here[0] + ': 화면을 불러오지 못해요')
        over = pg.evaluate('document.documentElement.scrollWidth - innerWidth')
        if over > 1:
            bad.append('%s: 화면이 옆으로 %dpx 넘쳐요' % (here[0], over))
        for u in pg.eval_on_selector_all('a[href]', 'a => a.map(x => x.href)'):
            path = unquote(urlparse(u).path).lstrip('/') or 'index.html'
            if u.startswith(base) and not (os.path.exists(os.path.join(root, path)) or os.path.exists(os.path.join(R.REPO, path))):
                bad.append('%s: 없는 곳으로 가는 링크 %s' % (here[0], path))
        hh = min(2600, pg.evaluate('document.documentElement.scrollHeight'))
        pg.screenshot(path=os.path.join(shots, '%s-%s.png' % (name, tag)), full_page=True,
                      clip={'x': 0, 'y': 0, 'width': pg.viewport_size['width'], 'height': hh})

    def least(key, n):
        count[key] = min(count.get(key, n), n)

    for name, h in SCREENS:
        here[0] = '%s/%s' % (tag, name)
        pg.goto('about:blank')
        pg.goto(base + h)
        shot(name)
        if name == 'home':
            least('작품', pg.locator('.work').count())
        elif name == 'grammar':
            least('문법', pg.locator('.rule').count())
        elif name.startswith('work'):
            least('문법 ' + name, pg.locator('.rule').count())
            if pg.locator('.stage h3').count():
                a = pg.locator('.stage h3').inner_text()
                pg.keyboard.press('ArrowRight')
                if pg.locator('.stage h3').inner_text() == a:
                    bad.append(here[0] + ': 화살표 키로 장면이 넘어가지 않아요')
    # 담기 → 조립대 → 새로고침해도 남기
    here[0] = tag + '/담기'
    pg.goto('about:blank')
    pg.goto(base + '#/grammar')
    pg.wait_for_selector('.rule')
    pg.locator('.rule button[aria-pressed]').nth(0).click()
    pg.locator('.rule button[aria-pressed]').nth(3).click()
    if pg.evaluate('JSON.parse(localStorage.getItem("lab-picks") || "[]").length') != 2:
        bad.append(here[0] + ': 문법 두 개를 담았는데 두 개가 아니에요')
    pg.goto('about:blank')
    pg.goto(base + '#/bench')
    pg.wait_for_selector('#what')
    pg.fill('#what', '영어 단어 외우기 앱')
    order = pg.locator('.out pre').inner_text()
    if '영어 단어 외우기 앱' not in order or len(order) < 300:
        bad.append(here[0] + ': 주문서가 제대로 만들어지지 않아요')
    pg.reload()
    shot('bench-picked')
    if '영어 단어 외우기 앱' not in pg.locator('.out pre').inner_text():
        bad.append(here[0] + ': 새로고침하면 주문서가 사라져요')


# ---------- 바뀐 내용 검사 ----------
def read(root, rel):
    with open(os.path.join(root, rel), encoding='utf-8') as f:
        return f.read()


def tree(root):
    out = {}
    for top in COPY:
        p = os.path.join(root, top)
        files = [p] if os.path.isfile(p) else [os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs]
        for f in files:
            with open(f, 'rb') as fh:
                out[os.path.relpath(f, root).replace('\\', '/')] = hash(fh.read().replace(b'\r\n', b'\n'))
    return out


def changes(jd):
    a, b = tree(R.REPO), tree(jd)
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def diff_text(jd):
    out = []
    for rel in ALLOWED:
        out += difflib.unified_diff(read(R.REPO, rel).splitlines(), read(jd, rel).splitlines(), 'a/' + rel, 'b/' + rel, lineterm='', n=1)
    return '\n'.join(out)


RISKY = r'innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|sendBeacon|XMLHttpRequest|WebSocket|document\.cookie|@import|<iframe|<script'


def guard(jd, changed):
    bad = ['고치면 안 되는 파일을 건드렸어요: ' + f for f in changed if f not in ALLOWED]
    if [f for f in ALLOWED if not os.path.exists(os.path.join(jd, f))]:
        return bad + ['있어야 할 파일이 없어요']
    d = [l for l in diff_text(jd).splitlines() if l[:1] in '+-' and l[:3] not in ('+++', '---')]
    n = sum(len(l) for l in d)
    if len(d) > MAX_LINES or n > MAX_CHARS:
        bad.append('한 번에 너무 많이 고쳤어요(%d줄, %d자). 한 가지만 작게 고쳐 주세요' % (len(d), n))
    old, new = (''.join(read(r, f) for f in ALLOWED) for r in (R.REPO, jd))
    for what, rx in (('바깥 주소', r'(?:https?:)?//[\w.-]+\.[a-z]{2,}'), ('위험한 코드', RISKY), ('네트워크 요청', r'\bfetch\(|\bimport\(')):
        o, w = re.findall(rx, old), re.findall(rx, new)
        extra = sorted({x for x in w if w.count(x) > o.count(x)} if what != '바깥 주소' else set(w) - set(o))
        if extra:
            bad.append('%s가 늘었어요: %s' % (what, ', '.join(extra)))
    if re.search(r'[A-Za-z]:[\\/]Users|127\.0\.0\.1|localhost', '\n'.join(l for l in d if l[0] == '+')):
        bad.append('이 PC의 주소나 경로가 들어갔어요')
    return bad


# ---------- GPT ----------
def codex(cwd, prompt, schema, out, images=(), write=False, timeout=2400):
    args = [R.codex_cmd(), 'exec', '--skip-git-repo-check', '--ephemeral', '-s', 'workspace-write' if write else 'read-only', '-C', cwd]
    for i in images:
        args += ['-i', i]
    args += ['--output-schema', os.path.join(R.HERE_IMPROVE, schema), '-o', out, '-']
    if os.path.exists(out):
        os.remove(out)
    try:
        r = subprocess.run(args, cwd=cwd, input=prompt, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout, creationflags=R.NOWIN)
    except subprocess.TimeoutExpired:
        return None, '%d분 안에 끝나지 않았어요' % (timeout // 60)
    text = (r.stdout or '') + (r.stderr or '')
    with open(out + '.log', 'w', encoding='utf-8') as f:
        f.write(text)
    ans = R.jload(out, None)
    if r.returncode and any(w in text.lower() for w in R.LIMIT_WORDS):
        return None, 'limit'
    return ans, '' if ans else 'JSON 답이 없어요 (종료 코드 %s)' % r.returncode


def pair(before, after, dst):
    """가장 많이 바뀐 화면을 전/후로 나란히 붙여요."""
    from PIL import Image, ImageChops
    a, b = Image.open(before).convert('RGB'), Image.open(after).convert('RGB')
    h = max(a.height, b.height)
    A, B = (Image.new('RGB', (a.width, h), 'white') for _ in range(2))
    A.paste(a), B.paste(b)
    box = ImageChops.difference(A, B).getbbox()
    top = max(0, (box[1] if box else 0) - 160)
    bot = min(h, top + int(a.width * 1.9 if a.width < 600 else a.width * .8))
    im = Image.new('RGB', (a.width * 2 + 24, bot - top), (255, 59, 48))
    im.paste(A.crop((0, top, a.width, bot)), (0, 0))
    im.paste(B.crop((0, top, a.width, bot)), (a.width + 24, 0))
    im.thumbnail((1600, 1600))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    im.save(dst, quality=82, optimize=True)


def moved(before, after):
    """화면별로 얼마나 바뀌었는지, 많이 바뀐 순서로."""
    from PIL import Image, ImageChops, ImageStat
    out = []
    for f in sorted(os.listdir(after)):
        if not f.endswith('.png') or not os.path.exists(os.path.join(before, f)):
            continue
        a, b = (Image.open(os.path.join(d, f)).convert('L') for d in (before, after))
        h = max(a.height, b.height)
        A, B = Image.new('L', (a.width, h)), Image.new('L', (a.width, h))
        A.paste(a), B.paste(b)
        out.append((ImageStat.Stat(ImageChops.difference(A, B)).mean[0], f))
    return [f for v, f in sorted(out, reverse=True) if v > 0]


# ---------- 실행 ----------
def due(st):
    today = datetime.date.today()
    if st.get('tried') == today.isoformat():
        return False
    return not st.get('done') or (today - datetime.date.fromisoformat(st['done'])).days >= EVERY


def run(mod, force=False, dry=False):
    global R
    R = mod
    R.HERE_IMPROVE = os.path.join(R.REPO, 'tools', 'auto', 'improve')
    stp = os.path.join(R.HOME, 'improve.json')
    st = R.jload(stp, {})
    if not force and not due(st):
        return
    today = datetime.date.today().isoformat()
    name, ask = FOCUS[st.get('n', 0) % len(FOCUS)]
    R.log('분해실 주간 개선 시작:', name)
    if not dry:
        st['tried'] = today
        R.jsave(stp, st)
    res, note = attempt(name, ask, today, dry)
    R.log('분해실 주간 개선 %s: %s' % (res, note))
    if dry:
        return
    if res == 'limit':
        return  # 시도로 세지 않고 다음 날 다시 해요
    st['fails'] = 0 if res in ('ok', 'skip') else st.get('fails', 0) + 1
    if res in ('ok', 'skip') or st['fails'] >= TRIES:
        st.update(done=today, n=st.get('n', 0) + 1, fails=0)
    R.jsave(stp, st)


def attempt(name, ask, today, dry):
    root = os.path.join(R.HOME, 'jobs', today, '_improve')
    shutil.rmtree(root, ignore_errors=True)
    jd, before, after = (os.path.join(root, x) for x in ('site', 'before', 'after'))
    os.makedirs(jd)
    for c in COPY:
        s = os.path.join(R.REPO, c)
        (shutil.copytree if os.path.isdir(s) else shutil.copy)(s, os.path.join(jd, c))
    known, base = audit(jd, before)
    if any(not v for v in base.values()) or len(base) < 5:
        return 'fail', '고치기 전 화면부터 열리지 않아요: ' + '; '.join(known)[:400]
    shutil.copytree(before, os.path.join(jd, 'shots'))
    shutil.copy(os.path.join(R.HERE_IMPROVE, 'AGENTS.md'), jd)
    logp = os.path.join(R.REPO, 'docs', 'weekly', 'README.md')
    with open(os.path.join(jd, 'HISTORY.md'), 'w', encoding='utf-8') as f:
        f.write(open(logp, encoding='utf-8').read() if os.path.exists(logp) else '(아직 없음)\n')
    imgs = [os.path.join(before, '%s-%s.png' % (s, v)) for s in ('home', 'work', 'grammar', 'bench-picked') for v in ('phone', 'desktop')]
    task = 'Follow AGENTS.md.\nThis week\'s focus: %s. %s\n' % (name, ask)
    task += 'Attached screenshots, in order: home, work, grammar, bench with picks; each phone then desktop.\n'
    if known:
        task += 'The checker already sees these problems on the current site (fixing one counts as an improvement):\n- ' + '\n- '.join(known) + '\n'
    prompt, why = task, ''
    for i in range(2):
        ans, err = codex(jd, prompt, 'make.schema.json', os.path.join(root, 'make%d.json' % i), imgs, write=True)
        if err == 'limit':
            return 'limit', '구독 사용량 제한이에요. 다음에 다시 해요'
        if not ans:
            return 'fail', err
        changed = changes(jd)
        if ans['status'] == 'skip':
            return ('skip', ans['why']) if not changed else ('fail', '건너뛴다면서 파일을 고쳤어요')
        if not changed:
            return 'fail', '고쳤다고 했지만 바뀐 파일이 없어요'
        bad = guard(jd, changed)
        if not bad:
            shutil.rmtree(after, ignore_errors=True)
            probs, now = audit(jd, after)
            bad = [p for p in probs if p not in known]
            bad += ['%s 수가 %d에서 %d로 줄었어요' % (k, v, now.get(k, 0)) for k, v in base.items() if now.get(k, 0) < v]
        R.log('  고친 것:', ans['title'], '| 검사', '통과' if not bad else '; '.join(bad))
        if not bad:
            ok, why = review(jd, root, before, after, ans, i)
            if ok is None:
                return ('limit' if why == 'limit' else 'fail'), why
            R.log('  검토:', '통과' if ok else '반려', why)
            if ok:
                return publish(jd, before, after, ans, name, today, dry)
            bad = ['검토에서 반려됐어요: ' + why]
        prompt = task + ('You already edited the files in this directory (title: %s). It was not accepted:\n- %s\n'
                         'Fix exactly these problems, or restore the original behaviour where you cannot. Then answer again.\n') % (ans['title'], '\n- '.join(bad))
    return 'fail', '; '.join(bad)[:600]


def review(jd, root, before, after, ans, i):
    top = moved(before, after)[:3]
    if not top:
        imgs, seen = [], 'No still screen changed visibly; the change may be in behaviour.'
    else:
        imgs = [os.path.join(d, f) for f in top for d in (before, after)]
        seen = 'Attached screenshots in before/after pairs: ' + ', '.join(top)
    prompt = (
        'You are the owner\'s strict editor. You did not make this change. Read AGENTS.md for what the site is for. Do not edit files.\n'
        'Someone changed the site. Claim: %s / %s / before: %s / after: %s\n%s\n\nDiff:\n%s\n\n'
        'Ship only if ALL are true: a real visitor would notice and like it; it serves 겪기 → 뜯기 → 다시 만들기; it looks finished on phone and desktop; '
        'it invents no facts, quotes or numbers; the Korean reads naturally in 해요체; the diff does what the claim says and has no bug.\n'
        'Otherwise reject and say concretely what to fix. `reason` is Korean, at most two sentences.'
    ) % (ans['title'], ans['why'], ans['before'], ans['after'], seen, diff_text(jd))
    v, err = codex(jd, prompt, 'review.schema.json', os.path.join(root, 'review%d.json' % i), imgs, timeout=1200)
    return (None, err) if not v else (v['verdict'] == 'ship', v['reason'])


def publish(jd, before, after, ans, name, today, dry):
    if dry:
        return 'dry', '%s (올리지 않았어요: %s)' % (ans['title'], jd)
    for rel in ALLOWED:
        shutil.copyfile(os.path.join(jd, rel), os.path.join(R.REPO, rel))
    idx = os.path.join(R.REPO, 'index.html')
    s = re.sub(r'(lab/lab\.(?:css|js)\?v=)[\w-]+', lambda m: m.group(1) + datetime.datetime.now().strftime('%Y%m%d%H%M'), read(R.REPO, 'index.html'))
    with open(idx, 'w', encoding='utf-8') as f:
        f.write(s)
    wk = os.path.join(R.REPO, 'docs', 'weekly')
    os.makedirs(wk, exist_ok=True)
    top, pic = moved(before, after), ''
    same = [f for f in top if f.startswith(ans['screen'])]
    if top:
        pair(*(os.path.join(d, (same or top)[0]) for d in (before, after)), os.path.join(wk, today + '.jpg'))
        pic = '\n![왼쪽이 전, 오른쪽이 후](%s.jpg)\n' % today
    lp = os.path.join(wk, 'README.md')
    if not os.path.exists(lp):
        with open(lp, 'w', encoding='utf-8') as f:
            f.write('# 분해실 주간 개선\n\n일주일에 한 번 GPT가 분해실을 써 보고 한 가지를 고쳐요. 왼쪽이 전, 오른쪽이 후예요.\n')
    with open(lp, 'a', encoding='utf-8') as f:
        f.write('\n## %s · %s\n\n- 살펴본 것: %s\n- 이유: %s\n- 전: %s\n- 후: %s\n%s' % (today, ans['title'], name, ans['why'], ans['before'], ans['after'], pic))
    R.sh(['git', 'add', '-A', *ALLOWED, 'docs/weekly'])
    msg = '분해실 주간 개선: %s\n\n%s\n\nGPT(Codex CLI)가 고치고 tools/auto/improve.py가 검사 후 등록' % (ans['title'], ans['why'])
    return 'ok', ans['title'] + (' · 올렸어요' if R.commit_push(msg) else ' · 푸시하지 못했어요. 다음 실행 때 다시 올려요')
