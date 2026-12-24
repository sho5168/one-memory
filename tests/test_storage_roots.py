"""storage_roots.py と setup.py の記憶フォルダ候補（会社の保存先を先に、会社のPCでは個人のクラウドを出さない）の確認。"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import setup as setup_module  # noqa: E402
import storage_roots  # noqa: E402


class Roots(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.home = Path(self.folder.name) / '山田 太郎'
        self.home.mkdir()

    def tearDown(self):
        self.folder.cleanup()

    def mk(self, *parts):
        path = self.home.joinpath(*parts)
        path.mkdir(parents=True)
        return path

    def labels(self, work_pc=None):
        return [(label, p) for label, p in setup_module.vault_candidates(self.home, [], work_pc)]

    def test_personal_clouds_are_listed_and_labeled_plainly(self):
        self.mk('OneDrive')
        self.mk('Dropbox')
        self.mk('Library', 'Mobile Documents', 'com~apple~CloudDocs')
        self.mk('Library', 'CloudStorage', 'GoogleDrive-x', 'My Drive')
        items = self.labels()
        labels = [label for label, _ in items]
        self.assertIn('個人の OneDrive', labels)
        self.assertIn('個人の Dropbox', labels)
        self.assertTrue(any('個人の iCloud' in l for l in labels))
        self.assertTrue(any('Google ドライブ' in l for l in labels))
        self.assertIn('このPCの中だけ（ほかのPCとは共有されません）', labels)

    def test_company_and_personal_onedrive_both_listed(self):
        self.mk('OneDrive')
        company = self.mk('OneDrive - 株式会社 サンプル')
        items = self.labels()
        self.assertIn(('会社の OneDrive（株式会社 サンプル）', company / 'Agent Memory'), items)
        self.assertIn('個人の OneDrive', [l for l, _ in items])
        self.assertIn('このPCの中だけ', items[-1][0])

    def test_mac_cloudstorage_names(self):
        company = self.mk('Library', 'CloudStorage', 'OneDrive-Contoso')
        self.mk('Library', 'CloudStorage', 'OneDrive-Personal')
        self.mk('Library', 'CloudStorage', 'OneDrive-SharedLibraries-Contoso')
        items = self.labels()
        self.assertIn(('会社の OneDrive（Contoso）', company / 'Agent Memory'), items)
        self.assertEqual(len([1 for label, _ in items if 'OneDrive' in label]), 2)

    def test_sharepoint_synced_folder_is_listed_but_not_recommended(self):
        onedrive = self.mk('OneDrive - Contoso')
        library = self.mk('Contoso', '営業部 - 共有ドキュメント')
        items = self.labels()
        self.assertTrue(any(p == library / 'Agent Memory' and label.startswith('会社の SharePoint') for label, p in items))
        # 会社の OneDrive が無いときは、SharePoint の同期フォルダを探さない（名前だけでは判別できない）

    def test_dropbox_business(self):
        company = self.mk('Dropbox (サンプル社)')
        self.mk('Dropbox')
        items = self.labels()
        self.assertIn(('会社の Dropbox（サンプル社）', company / 'Agent Memory'), items)
        self.assertIn('個人の Dropbox', [l for l, _ in items])

    def test_documents_under_onedrive_is_labeled(self):
        onedrive = self.mk('OneDrive - Contoso')
        (onedrive / 'Documents').mkdir()
        try:
            (self.home / 'Documents').symlink_to(onedrive / 'Documents', target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('シンボリックリンクを作れない環境')
        kind, label = storage_roots.classify_path(self.home / 'Documents' / 'Agent Memory', self.home, [])
        self.assertEqual(kind, storage_roots.COMPANY)
        self.assertIn('会社の OneDrive', label)
        # 候補の重複は出さない
        paths = [p for _, p in self.labels()]
        self.assertEqual(len(paths), len(set(map(str, paths))))

    def test_interactive_recommends_cloud_and_lists_everything(self):
        self.mk('OneDrive')
        company = self.mk('OneDrive - Contoso')
        lines = []
        chosen = setup_module.choose_vault_text(lambda _q: '1', lines.append, self.home)
        self.assertEqual(chosen, str(company / 'Agent Memory'))
        self.assertTrue(any('おすすめはクラウド' in l for l in lines))
        self.assertEqual(setup_module.choose_vault_text(lambda _q: '/some/where', lambda _l: None, self.home), '/some/where')

    def test_classify_path(self):
        company = self.mk('OneDrive - Contoso')
        personal = self.mk('OneDrive')
        self.assertEqual(storage_roots.classify_path(company / 'Agent Memory', self.home, [])[0], storage_roots.COMPANY)
        self.assertEqual(storage_roots.classify_path(personal / 'x' / 'Agent Memory', self.home, [])[0], storage_roots.PERSONAL)
        self.assertEqual(storage_roots.classify_path(self.home / 'Agent Memory', self.home, [])[0], storage_roots.LOCAL)

    def test_macos_layout(self):
        cloud = ('Library', 'CloudStorage')
        company = self.mk(*cloud, 'OneDrive-株式会社サンプル')
        self.mk(*cloud, 'OneDrive-Personal')
        self.mk(*cloud, 'GoogleDrive-taro@example.jp', 'My Drive')
        self.mk(*cloud, 'Dropbox')
        self.mk(*cloud, 'Box-Box')
        self.mk('Library', 'Mobile Documents', 'com~apple~CloudDocs')
        self.mk('Documents')
        items = setup_module.vault_candidates(self.home, [])
        labels = [l for l, _ in items]
        self.assertIn(('会社の OneDrive（株式会社サンプル）', company / 'Agent Memory'), items)
        for expected in ('個人の OneDrive', '個人の iCloud Drive', '個人の Dropbox', 'このPCの中だけ（ほかのPCとは共有されません）'):
            self.assertIn(expected, labels)
        self.assertTrue(any(l.startswith('Google ドライブ（会社のアカウントらしい') for l in labels))
        self.assertTrue(any(l.startswith('Box') for l in labels))
        self.assertEqual(items[-1][1], self.home / 'Documents' / 'Agent Memory')
        for label, _ in items:
            self.assertNotIn('Windows', label)

    def test_windows_layout_with_fake_drive_letter(self):
        company = self.mk('OneDrive - 会社 名')
        self.mk('OneDrive')
        self.mk('Box')
        drive = Path(self.folder.name) / 'G' / 'マイドライブ'
        drive.mkdir(parents=True)
        items = setup_module.vault_candidates(self.home, [str(drive)])
        labels = [l for l, _ in items]
        self.assertIn(('会社の OneDrive（会社 名）', company / 'Agent Memory'), items)
        self.assertTrue(any(l.startswith('Google ドライブ') for l in labels))
        self.assertIn('Box（会社か個人かは、ここでは分かりません）', labels)

    def test_linux_has_only_local_and_typed_path(self):
        lines = []
        self.assertEqual(setup_module.vault_candidates(self.home, []), [('このPCの中だけ（ほかのPCとは共有されません）', self.home / 'Agent Memory')])
        answers = iter(['2', '/mnt/shared/AgentMemory'])
        self.assertEqual(setup_module.choose_vault_text(lambda _q: next(answers), lines.append, self.home), '/mnt/shared/AgentMemory')
        self.assertTrue(any('別の場所を入力する' in l for l in lines))


if __name__ == '__main__':
    unittest.main()
