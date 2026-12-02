"""スキルのフォルダを、claude.ai の「スキルをアップロード」用の zip にする（標準ライブラリだけ）。

python -X utf8 scripts/package_skill.py drive-capture --out <フォルダ>
→ <フォルダ>/drive-capture.zip（先頭に drive-capture/ があり、中に SKILL.md）
"""
import argparse
import sys
import zipfile
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / 'skills'


def package(name, out, skills=SKILLS):
    """skills/<name> を <out>/<name>.zip にして、そのパスを返す。無い名前は ValueError。"""
    source = Path(skills) / name
    if not (source / 'SKILL.md').is_file():
        raise ValueError('skills/%s/SKILL.md がありません' % name)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / (name + '.zip')
    with zipfile.ZipFile(str(target), 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob('*')):
            rel = path.relative_to(source)
            if path.is_file() and not any(part.startswith('.') or part == '__pycache__' for part in rel.parts):
                archive.write(str(path), '%s/%s' % (name, rel.as_posix()))
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description='スキルを claude.ai アップロード用の zip にする')
    parser.add_argument('name', help='skills/ の下のスキル名（例 drive-capture）')
    parser.add_argument('--out', required=True, help='zip を置くフォルダ')
    args = parser.parse_args(argv)
    try:
        print(package(args.name, args.out))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
