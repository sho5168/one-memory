"""外側のプラグインが、記憶のスクリプトへ足すための、小さく汎用の差し込み口。標準ライブラリだけ（Python 3.9 互換）。

外側のプラグインは、自分の scripts/ に memory_extension.py を置く（memory-dreaming・one-memory には無い。あれば読む）。
共有のスクリプトは、このモジュール経由で次の名前だけを見る（どれも省略できる。無ければ何も変わらない）。契約は docs/extension.md。

- NAMES: {設定ファイルの「起点ファイルの実名」の役割名: (キー, 既定名)}。vault_names が読む実名のキーを足す
- FOLDER_KEYS: NAMES のうち、フォルダのキー（名前の末尾の / を取る）。記憶のテーマ別フォルダではないので memory_compile は索引に入れない
- ROOT_FILE_KEYS: NAMES のうち、記憶フォルダの直下に置いてよいファイルのキー（vault_check の「余計なファイル」にしない）
- KEY_HEADINGS: セッション開始の文脈に入れる設定ファイルの節の見出し（先頭の語）を足す
- context_sections(vault, names, host, side_effects): 文脈に足す文章のリスト。vault・names が None のときはコネクタ経由
- doctor_items(host): doctor の点検項目のリスト
- add_arguments(parser) / prepare_setup(args): setup.py の引数を足す・指定の検査と、設定を書く関数（config_file, out を受ける）を返す
- starter_folders(names): setup.py が作るフォルダ [(実名, 雛形のフォルダ名)] を足す
- starter_text(template_name, text, names): setup.py が写す雛形の本文を加工する
- VAULT_FOLDER_NAME: setup.py が新しく作るときの既定のフォルダ名
"""

try:
    import memory_extension as _ext
except Exception:  # 無い（ImportError）ときも、壊れているときも、無いものとして動く（会話を止めない）
    _ext = None


def has_extension():
    return _ext is not None


def get(name, default=None):
    """差し込み口の値。無ければ default。"""
    return getattr(_ext, name, default) if _ext is not None else default


def call(name, *args, **kwargs):
    """差し込み口の関数を呼ぶ。無い・失敗したときは None（共有のスクリプトは、失敗で止まらない）。"""
    func = get(name)
    if not callable(func):
        return None
    try:
        return func(*args, **kwargs)
    except Exception:
        return None
