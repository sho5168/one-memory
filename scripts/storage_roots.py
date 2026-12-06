"""PC にある同期フォルダ（OneDrive・SharePoint・Google ドライブ・iCloud・Dropbox）を見つけ、会社の管理下か個人のものかを分ける。標準ライブラリだけ（Python 3.9 互換）。

初回設定（setup.py）の「記憶フォルダの候補」と、点検（doctor.py）・セッション開始の注入（memory_boot.py）の「会社の保存先か」の判定が使う。
読み取り専用。見つからないものは出さない。

区分（kind）:
- company  会社の OneDrive（`OneDrive - <組織名>`・Mac の `OneDrive-<組織名>`）、会社の SharePoint を同期したフォルダ（`~/<組織名>/<サイト - ライブラリ>`）、
           Dropbox Business（`Dropbox (<組織名>)`）、会社のメールアドレスの Google ドライブ（Gmail 以外のドメイン）
- personal 個人の OneDrive（`OneDrive`・`OneDrive-Personal`）・iCloud Drive・個人の Dropbox・Gmail の Google ドライブ
- unknown  Google ドライブ（会社か個人か、フォルダの名前だけでは分からないもの）
- local    ほかのフォルダ（このPCだけにあるフォルダ）

SharePoint の同期フォルダは、チームの共有の場所なので shared を true にする（ほかの人にも見える可能性があるため、おすすめにはしない）。
"""
import os
import re
from pathlib import Path

COMPANY, PERSONAL, UNKNOWN, LOCAL = 'company', 'personal', 'unknown', 'local'
PERSONAL_MAIL = ('gmail.com', 'googlemail.com')
HOME_IGNORE = {'documents', 'ドキュメント', 'desktop', 'デスクトップ', 'downloads', 'ダウンロード', 'pictures', 'ピクチャ', 'music', 'ミュージック',
               'videos', 'ビデオ', 'movies', 'library', 'appdata', 'applications', 'public', 'dropbox'}


def _dirs(base, pattern):
    try:
        return sorted(p for p in Path(base).glob(pattern) if p.is_dir())
    except OSError:
        return []


def _is_dir(path):
    try:
        return Path(path).is_dir()
    except OSError:
        return False


def onedrive_org(name):
    """OneDrive のフォルダ名から (区分, 組織名)。`OneDrive - 会社`・`OneDrive-会社` は会社、`OneDrive`・`OneDrive-Personal` は個人。"""
    match = re.match(r'^OneDrive\s*-\s*(.+)$', name, re.I)
    if match:
        org = match.group(1).strip()
        if org.lower() == 'personal' or org in ('個人用', '個人'):
            return PERSONAL, ''
        return COMPANY, org
    return PERSONAL, ''


def find_roots(home=None, windows_drives=None, use_env=None):
    """見つかった同期フォルダ [{'label', 'path', 'kind', 'shared', 'rank'}]。rank は小さいほど先（おすすめ順）。
    use_env が真（既定: home を指定しないとき）は、OneDriveCommercial・OneDriveConsumer の環境変数も見る。"""
    use_env = (home is None) if use_env is None else use_env
    home = Path(home) if home else Path.home()
    cloud = home / 'Library' / 'CloudStorage'
    found, seen = [], set()

    def add(label, path, kind, rank, shared=False):
        key = os.path.normcase(os.path.abspath(str(path)))
        if key in seen:
            return
        seen.add(key)
        found.append({'label': label, 'path': Path(path), 'kind': kind, 'shared': shared, 'rank': rank})

    onedrive_paths = _dirs(home, 'OneDrive*') + [p for p in _dirs(cloud, 'OneDrive-*') if 'sharedlibraries' not in p.name.lower().replace('-', '')]
    if use_env:
        for key in ('OneDriveCommercial', 'OneDriveConsumer'):
            value = os.environ.get(key)
            if value and _is_dir(value):
                onedrive_paths.append(Path(value))
    orgs = []
    commercial = os.environ.get('OneDriveCommercial') if use_env else None
    commercial = os.path.normcase(os.path.abspath(commercial)) if commercial else None
    for path in onedrive_paths:
        kind, org = onedrive_org(re.sub(r'^OneDrive-\s*', 'OneDrive - ', path.name))
        if kind == PERSONAL and commercial and os.path.normcase(os.path.abspath(str(path))) == commercial:
            kind, org = COMPANY, '会社'
        if kind == COMPANY:
            orgs.append(org)
            add('会社の OneDrive（%s）' % org, path, COMPANY, 0)
        else:
            add('個人の OneDrive', path, PERSONAL, 30)
    # SharePoint を同期したフォルダ: ~/<組織名>/<サイト - ライブラリ>（同じ組織の会社の OneDrive があるときだけ）
    for org in orgs:
        for parent in _dirs(home, '*'):
            if parent.name.startswith('.') or parent.name.lower() in HOME_IGNORE or parent.name.lower().startswith('onedrive'):
                continue
            if parent.name.lower() != org.lower():
                continue
            for library in _dirs(parent, '*'):
                if ' - ' in library.name and not library.name.startswith('.'):
                    add('会社の SharePoint（%s / %s）。チームで共有の場所なので、ほかの人にも見えるかもしれません' % (org, library.name),
                        library, COMPANY, 5, shared=True)
    # Dropbox（`Dropbox (会社名)` は会社、`Dropbox` は個人）
    for path in _dirs(home, 'Dropbox*') + _dirs(cloud, 'Dropbox*'):
        match = re.match(r'^Dropbox\s*[-(（]\s*(.+?)\s*[)）]?$', path.name)
        if match and match.group(1).lower() not in ('personal', '個人'):
            add('会社の Dropbox（%s）' % match.group(1), path, COMPANY, 1)
        else:
            add('個人の Dropbox', path, PERSONAL, 40)
    # Google ドライブ（メールアドレスが分かれば、会社か個人かの目安にする）
    drive_roots = []
    for drive in _dirs(cloud, 'GoogleDrive-*'):
        mail = drive.name[len('GoogleDrive-'):]
        for sub in ('My Drive', 'マイドライブ'):
            if (drive / sub).is_dir():
                drive_roots.append((drive / sub, mail))
    drives = windows_drives if windows_drives is not None else (['G:/My Drive', 'G:/マイドライブ'] if os.name == 'nt' else [])
    for text in drives:
        if _is_dir(text):
            drive_roots.append((Path(text), ''))
    for path, mail in drive_roots:
        domain = mail.split('@', 1)[1].lower() if '@' in mail else ''
        if domain and domain not in PERSONAL_MAIL:
            add('Google ドライブ（会社のアカウントらしい: %s）' % mail, path, COMPANY, 2)
        elif domain:
            add('個人の Google ドライブ（%s）' % mail, path, PERSONAL, 20)
        else:
            add('Google ドライブ（会社か個人かは、ここでは分かりません）', path, UNKNOWN, 10)
    # Box（会社のアカウントか個人かは名前では分からない）
    for path in _dirs(home, 'Box') + _dirs(cloud, 'Box-*'):
        add('Box（会社か個人かは、ここでは分かりません）', path, UNKNOWN, 15)
    icloud = home / 'Library' / 'Mobile Documents' / 'com~apple~CloudDocs'
    if _is_dir(icloud):
        add('個人の iCloud Drive', icloud, PERSONAL, 25)
    found.sort(key=lambda item: item['rank'])
    return found


def classify_path(path, home=None, windows_drives=None):
    """記憶フォルダの場所の区分 (kind, ラベル)。同期フォルダの中なら、その区分とラベル。それ以外は (local, 'このPCだけのフォルダ')。
    Documents が OneDrive へ移されている（フォルダのリダイレクト）ときも、実体の場所で判定する。"""
    if not path:
        return LOCAL, 'このPCだけのフォルダ'
    candidates = []
    try:
        candidates.append(os.path.normcase(os.path.abspath(str(path))))
        candidates.append(os.path.normcase(os.path.realpath(str(path))))
    except (OSError, ValueError):
        return LOCAL, 'このPCだけのフォルダ'
    best = None
    for root in find_roots(home, windows_drives):
        names = [os.path.normcase(os.path.abspath(str(root['path'])))]
        try:
            names.append(os.path.normcase(os.path.realpath(str(root['path']))))
        except OSError:
            pass
        for text in candidates:
            for base in names:
                if text == base or text.startswith(base.rstrip(os.sep) + os.sep):
                    if best is None or len(base) > best[0]:
                        best = (len(base), root)
    if best is None:
        return LOCAL, 'このPCだけのフォルダ'
    return best[1]['kind'], best[1]['label']


def is_shared_location(path, home=None, windows_drives=None):
    """記憶フォルダが、チームで共有される同期フォルダ（SharePoint のライブラリなど。find_roots の shared）の中にあるか。"""
    try:
        shared = [r['path'] for r in find_roots(home, windows_drives) if r.get('shared')]
        text = os.path.normcase(os.path.abspath(str(path)))
        real = os.path.normcase(os.path.realpath(str(path)))
        for root in shared:
            for base in (os.path.normcase(os.path.abspath(str(root))), os.path.normcase(os.path.realpath(str(root)))):
                for candidate in (text, real):
                    if candidate == base or candidate.startswith(base.rstrip(os.sep) + os.sep):
                        return True
    except (OSError, ValueError):
        pass
    return False
