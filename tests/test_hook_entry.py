"""フックの振り分け役 scripts/hook.py（1イベント1コマンド）の確認（標準ライブラリだけ・一時フォルダだけ）。

- 入口（claude-code・codex・cursor・antigravity）×イベントごとに、hook.py の出力が、これまでの別々のコマンドの出力を合わせたものと同じ
- 部品は1イベントに1回ずつ・1つ失敗してもほかは動く・外側のプラグインの部品の差し込み
- 0.19.0 の定義ファイルは、イベントごとにコマンド1つ。前の版（0.18.0）の定義ファイルの部品を、0.36.0 で外したメモリの点検（memory_hook・SessionEnd）のほかは1つも落としていない（更新の試験）
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
SAMPLE = ROOT / 'examples' / 'sample-vault'
sys.path.insert(0, str(SCRIPTS))

import helpers  # noqa: E402,F401
import conductor  # noqa: E402
import hook  # noqa: E402
import memory_boot  # noqa: E402
import memory_compile  # noqa: E402
import memory_hooks  # noqa: E402
import memory_recall  # noqa: E402
import upkeep  # noqa: E402

# 前の版（0.18.0）の定義ファイル。イベントごとの部品が、新しい版でも1つも欠けていないことを確かめるために、そのまま埋め込む
PREVIOUS_CLAUDE = r'''{
  "description": "セッション開始で、記憶フォルダの要点と書く規則と出力形式の規則を入れる。初回設定が済んでいなければ、設定を始めるか利用者に尋ねる文脈を入れる。依頼ごとに、関係しそうな記憶を最大3行だけ先回りで渡す。あわせて、同梱の memory-dreaming が Claude Code 自身のメモリを読み取り専用で点検し、気になる点があるときだけ案内する（セッション終了では時刻を記録するだけ。止めるときは ~/.claude/memory-dreaming/settings.json に {\"hooks\": false}）（Claude Code 用。どの失敗でも会話を止めない）。",
  "hooks": {
    "SessionStart": [
      {
        "matcher": "startup|resume|clear|compact",
        "hooks": [
          {
            "type": "command",
            "command": "python3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_boot.py\" --host claude-code 2>/dev/null || py -3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_boot.py\" --host claude-code 2>/dev/null || python -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_boot.py\" --host claude-code 2>/dev/null || true",
            "timeout": 10
          }
        ]
      },
      {
        "matcher": "startup|resume",
        "hooks": [
          {
            "type": "command",
            "command": "python3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_hook.py\" session-start 2>/dev/null || py -3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_hook.py\" session-start 2>/dev/null || python -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_hook.py\" session-start 2>/dev/null || true",
            "timeout": 10
          }
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_recall.py\" --host claude-code 2>/dev/null || py -3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_recall.py\" --host claude-code 2>/dev/null || python -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_recall.py\" --host claude-code 2>/dev/null || true",
            "timeout": 5
          }
        ]
      }
    ],
    "SessionEnd": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_hook.py\" session-end 2>/dev/null || py -3 -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_hook.py\" session-end 2>/dev/null || python -X utf8 \"${CLAUDE_PLUGIN_ROOT}/scripts/memory_hook.py\" session-end 2>/dev/null || true",
            "timeout": 5
          }
        ]
      }
    ]
  }
}'''
PREVIOUS_CODEX = r'''{
  "description": "セッション開始で、記憶フォルダの要点と書く規則と出力形式の規則を入れる。依頼ごとに、関係しそうな記憶を最大3行だけ先回りで渡す（Codex 用。どの失敗でも会話を止めない）。",
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 -X utf8 \"${PLUGIN_ROOT}/scripts/memory_boot.py\" --host codex 2>/dev/null || py -3 -X utf8 \"${PLUGIN_ROOT}/scripts/memory_boot.py\" --host codex 2>/dev/null || python -X utf8 \"${PLUGIN_ROOT}/scripts/memory_boot.py\" --host codex 2>/dev/null || true",
            "timeout": 10
          }
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 -X utf8 \"${PLUGIN_ROOT}/scripts/memory_recall.py\" --host codex 2>/dev/null || py -3 -X utf8 \"${PLUGIN_ROOT}/scripts/memory_recall.py\" --host codex 2>/dev/null || python -X utf8 \"${PLUGIN_ROOT}/scripts/memory_recall.py\" --host codex 2>/dev/null || true",
            "timeout": 5
          }
        ]
      }
    ]
  }
}'''
PREVIOUS_CURSOR = r'''{
  "version": 1,
  "hooks": {
    "sessionStart": [
      {
        "command": "python3 -X utf8 \"${CURSOR_PLUGIN_ROOT}/scripts/memory_boot.py\" --host cursor --format cursor 2>/dev/null || py -3 -X utf8 \"${CURSOR_PLUGIN_ROOT}/scripts/memory_boot.py\" --host cursor --format cursor 2>/dev/null || python -X utf8 \"${CURSOR_PLUGIN_ROOT}/scripts/memory_boot.py\" --host cursor --format cursor 2>/dev/null || echo {}",
        "timeout": 10
      }
    ]
  }
}'''
PREVIOUS_ANTIGRAVITY = r'''{
  "one-memory": {
    "SessionStart": [
      {
        "type": "command",
        "command": "python3 -X utf8 ./scripts/memory_boot.py --host antigravity --format antigravity 2>/dev/null || py -3 -X utf8 ./scripts/memory_boot.py --host antigravity --format antigravity 2>/dev/null || python -X utf8 ./scripts/memory_boot.py --host antigravity --format antigravity 2>/dev/null || echo {}",
        "timeout": 10
      }
    ]
  }
}'''


def without_conductor(out):
    """hook.py の claude 形式の出力から、指揮の短い文（conductor。試験は test_conductor.py）を取り除く。ほかの部品との比べ合わせのため。"""
    try:
        data = json.loads(out.decode('utf-8'))
        context = data['hookSpecificOutput']['additionalContext']
    except Exception:
        return out
    if not context.startswith('[指揮（'):
        return out
    tail = conductor.sections(conductor.source_text())['守ること']
    rest = context.split(tail + '\n\n', 1)[1] if (tail + '\n\n') in context else ''
    if not rest:
        return b''
    data['hookSpecificOutput']['additionalContext'] = rest
    ending = '\r\n' if out.endswith(b'\r\n') else '\n'   # Windows の print は CRLF
    return (json.dumps(data, ensure_ascii=False) + ending).encode('utf-8')


def run(script, args, stdin, env):
    data = stdin if isinstance(stdin, bytes) else (stdin or '').encode('utf-8')
    done = subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / script)] + list(args), input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=env['HOME'], timeout=120)
    assert done.returncode == 0, done.stderr.decode('utf-8', 'replace')
    if script == 'hook.py' and '--print' not in args:
        return without_conductor(done.stdout)
    return done.stdout


class Base(unittest.TestCase):
    CWD = '/work/demo'

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name)
        self.vault = self.base / 'vault'
        shutil.copytree(str(SAMPLE), str(self.vault))
        self.assertTrue(memory_compile.compile_vault(self.vault, date(2026, 11, 28))['ok'])
        self.count = 0
        patcher = mock.patch.object(conductor, 'hook_text', return_value='')   # 指揮の短い文は test_conductor.py で確かめる。ここでは、ほかの部品の動きだけを見る
        patcher.start()
        self.addCleanup(patcher.stop)
        with mock.patch.dict(os.environ, {'WORK_AGENT_CONFIG': str(self.base / 'none.json')}):
            upkeep.write_seen()   # 更新のあとの見直しの案内（upkeep。試験は test_upkeep.py）は、ここでは出ない形にしておく

    def new_env(self):
        """実際の ~/.claude に触れない、仮の HOME と設定フォルダ。"""
        self.count += 1
        home = self.base / ('home%d' % self.count)
        home.mkdir()
        env = dict(os.environ)
        for key in ('WORK_AGENT_RECALL', 'WORK_AGENT_HOST', 'WORK_AGENT_MEMORY_BOOT', 'CODEX_HOME', 'WORK_AGENT_ROOT'):
            env.pop(key, None)
        env.update({'HOME': str(home), 'USERPROFILE': str(home), 'CLAUDE_CONFIG_DIR': str(home / 'claude'), 'PYTHONUTF8': '1',
                    'WORK_AGENT_VAULT': str(self.vault), 'WORK_AGENT_CONFIG': str(self.base / 'none.json')})
        return env

    def payload(self, event='SessionStart', source='startup', session='sid-1', **extra):
        data = {'hook_event_name': event, 'session_id': session, 'cwd': self.CWD}
        if source:
            data['source'] = source
        data.update(extra)
        return json.dumps(data)

    def context_of(self, out):
        return json.loads(out.decode('utf-8'))['hookSpecificOutput']['additionalContext']


class Equivalence(Base):
    """hook.py の出力が、これまでの別々のコマンドの出力を合わせたものと同じ。"""

    def test_boot_is_byte_identical_for_every_host(self):
        cases = (('claude-code', [], self.payload() if False else None), ('codex', [], None), ('cursor', ['--format', 'cursor'], None),
                 ('antigravity', ['--format', 'antigravity'], None))
        for host, fmt, _ in cases:
            for stdin in (self.payload(), json.dumps({'hookEventName': 'SessionStart'}), '', 'not json', json.dumps({'hook_event_name': 'Stop'})):
                with self.subTest(host=host, stdin=stdin):
                    old = run('memory_boot.py', ['--host', host] + fmt, stdin, self.new_env())
                    new = run('hook.py', ['session-start', '--host', host] + fmt, stdin, self.new_env())
                    self.assertEqual(old, new)
        # 中身がある（空の出力どうしの一致ではない）
        out = run('hook.py', ['session-start', '--host', 'claude-code'], self.payload(), self.new_env())
        self.assertIn('記憶', self.context_of(out))

    def test_format_defaults_to_the_host(self):
        for host in ('cursor', 'antigravity'):
            explicit = run('hook.py', ['session-start', '--host', host, '--format', host], '{}', self.new_env())
            implicit = run('hook.py', ['session-start', '--host', host], '{}', self.new_env())
            self.assertEqual(explicit, implicit)

    def test_prompt_is_byte_identical(self):
        for host in ('claude-code', 'codex'):
            for prompt in ('昼に会議入れていい？', 'Pythonのデコレータを説明して', ''):
                with self.subTest(host=host, prompt=prompt):
                    stdin = json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': prompt})
                    old = run('memory_recall.py', ['--host', host], stdin, self.new_env())
                    new = run('hook.py', ['prompt', '--host', host], stdin, self.new_env())
                    self.assertEqual(old, new)
        related = run('hook.py', ['prompt', '--host', 'claude-code'],
                      json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': '昼に会議入れていい？'}), self.new_env())
        self.assertIn('関連しそうな記憶', self.context_of(related))
        self.assertEqual(json.loads(related.decode('utf-8'))['hookSpecificOutput']['hookEventName'], 'UserPromptSubmit')

    def test_prompt_other_event_name_is_ignored_like_before(self):
        stdin = json.dumps({'hook_event_name': 'Stop', 'prompt': '昼に会議入れていい？'})
        self.assertEqual(run('hook.py', ['prompt', '--host', 'codex'], stdin, self.new_env()), b'')
        self.assertEqual(run('memory_recall.py', ['--host', 'codex'], stdin, self.new_env()), b'')

    def test_session_end_is_accepted_and_prints_nothing(self):
        # 内蔵の部品は無いが、外側のプラグインの部品と、古い登録のために受け付ける
        for host in ('claude-code', 'codex'):
            self.assertEqual(run('hook.py', ['session-end', '--host', host], self.payload('SessionEnd', source=None), self.new_env()), b'', host)

    def test_old_commands_still_work_directly(self):
        env = self.new_env()
        for script, args in (('memory_boot.py', ['--host', 'claude-code']), ('memory_recall.py', ['--host', 'claude-code']),
                             ('memory_boot.py', ['--print'])):
            run(script, args, self.payload(), env)   # 終了コード0（run が確かめる）


class PrintMode(Base):
    """手での読み込み（--print）。memory_boot.py --print と同じ素の文。副作用なし。"""

    def test_print_equals_memory_boot_print_for_every_host(self):
        for host in ('claude-code', 'codex', 'cursor', 'antigravity'):
            with self.subTest(host=host):
                old = run('memory_boot.py', ['--host', host, '--print'], '', self.new_env())
                new = run('hook.py', ['session-start', '--host', host, '--print'], self.payload(), self.new_env())
                self.assertEqual(old, new)
                self.assertIn('記憶', new.decode('utf-8'))

    def test_print_puts_extension_text_first_and_ignores_stdin(self):
        ext = types.SimpleNamespace(hook_components=lambda event, host: [{'name': 'rules', 'run': lambda ctx: 'RULES' if ctx.valid else None, 'where': 'first'}])
        with mock.patch.object(memory_hooks, '_ext', ext), mock.patch.object(memory_hooks, '_loaded', True), \
                mock.patch.object(memory_boot, 'memory_context', return_value='CONTEXT') as context:
            out = io.StringIO()
            with mock.patch.object(sys, 'stdout', out):
                hook.main(['session-start', '--host', 'antigravity', '--print'])
        self.assertEqual(out.getvalue(), 'RULES\n\nCONTEXT\n')
        self.assertEqual(context.call_args.kwargs.get('side_effects'), False)

    def test_print_for_other_events_prints_nothing(self):
        out = io.StringIO()
        with mock.patch.object(sys, 'stdout', out):
            hook.main(['prompt', '--host', 'codex', '--print'])
        self.assertEqual(out.getvalue(), '')


class Components(Base):
    def payload_dict(self, **kw):
        return json.loads(self.payload(**kw))

    def test_registered_components_in_order(self):
        self.assertEqual(hook.registered('session-start', 'claude-code'), ['conductor', 'memory_boot', 'upkeep', 'recall_index'])
        self.assertEqual(hook.registered('session-start', 'codex'), ['conductor', 'memory_boot', 'upkeep', 'recall_index'])
        self.assertEqual(hook.registered('session-start', 'cursor'), ['memory_boot', 'upkeep', 'recall_index'])
        self.assertEqual(hook.registered('session-start', 'antigravity'), ['memory_boot', 'upkeep', 'recall_index'])
        self.assertEqual(hook.registered('prompt', 'claude-code'), ['memory_recall', 'backfill'])
        self.assertEqual(hook.registered('prompt', 'codex'), ['memory_recall', 'backfill'])
        self.assertEqual(hook.registered('session-end', 'claude-code'), [])
        self.assertEqual(hook.registered('session-end', 'codex'), [])
        self.assertEqual(hook.registered('stop', 'codex'), [])

    def test_each_component_runs_exactly_once_per_event(self):
        env = self.new_env()
        with mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': env['CLAUDE_CONFIG_DIR']}), \
                mock.patch.object(memory_boot, 'combined', return_value='BOOT') as boot, \
                mock.patch.object(memory_recall, 'recall_text', return_value='RECALL') as recall:
            texts = hook.collect('session-start', 'claude-code', 'claude', self.payload_dict())
            self.assertEqual(texts, ['BOOT'])
            self.assertEqual((boot.call_count, recall.call_count), (1, 0))
            self.assertEqual(hook.collect('prompt', 'claude-code', 'claude', self.payload_dict(event='UserPromptSubmit', prompt='x')), ['RECALL'])
            self.assertEqual((boot.call_count, recall.call_count), (1, 1))
            self.assertEqual(hook.collect('session-end', 'claude-code', 'claude', self.payload_dict(event='SessionEnd')), [])
            self.assertEqual((boot.call_count, recall.call_count), (1, 1))

    def test_main_runs_each_component_once(self):
        out = io.StringIO()
        with mock.patch.object(memory_boot, 'combined', return_value='BOOT') as boot, \
                mock.patch.object(upkeep, 'session_start_text', return_value=None) as keep, \
                mock.patch.object(sys, 'stdin', io.StringIO(self.payload())), mock.patch.object(sys, 'stdout', out):
            self.assertEqual(hook.main(['session-start', '--host', 'claude-code']), 0)
        self.assertEqual((boot.call_count, keep.call_count), (1, 1))
        self.assertEqual(json.loads(out.getvalue())['hookSpecificOutput']['additionalContext'], 'BOOT')

    def test_a_failing_component_does_not_stop_the_others(self):
        env = self.new_env()
        ext = types.SimpleNamespace(hook_components=lambda event, host: [lambda ctx: 'AFTER'])
        with mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': env['CLAUDE_CONFIG_DIR'], 'HOME': env['HOME']}), \
                mock.patch.object(memory_hooks, '_ext', ext), mock.patch.object(memory_hooks, '_loaded', True):
            for broken in (RuntimeError('boom'), SystemExit(3), KeyError('x')):
                with self.subTest(broken=broken), mock.patch.object(memory_boot, 'combined', side_effect=broken):
                    texts = hook.collect('session-start', 'claude-code', 'claude', self.payload_dict(session='f-%s' % type(broken).__name__))
                    self.assertEqual(texts, ['AFTER'])
        with mock.patch.object(memory_boot, 'combined', return_value='BOOT'), \
                mock.patch.object(upkeep, 'session_start_text', side_effect=RuntimeError('boom')):
            self.assertEqual(hook.collect('session-start', 'claude-code', 'claude', self.payload_dict()), ['BOOT'])
        with mock.patch.object(memory_recall, 'recall_text', side_effect=RuntimeError('boom')):
            self.assertEqual(hook.collect('prompt', 'claude-code', 'claude', self.payload_dict(event='UserPromptSubmit', prompt='x')), [])

    def test_main_never_fails_and_prints_json_for_cursor_and_antigravity(self):
        for fmt in ('cursor', 'antigravity'):
            out = io.StringIO()
            with mock.patch.object(memory_boot, 'combined', side_effect=RuntimeError('boom')), \
                    mock.patch.object(sys, 'stdin', io.StringIO('{}')), mock.patch.object(sys, 'stdout', out):
                self.assertEqual(hook.main(['session-start', '--host', fmt, '--format', fmt]), 0)
            self.assertEqual(json.loads(out.getvalue()), {})
        out = io.StringIO()
        with mock.patch.object(memory_boot, 'combined', side_effect=RuntimeError('boom')), \
                mock.patch.object(sys, 'stdin', io.StringIO(self.payload())), mock.patch.object(sys, 'stdout', out):
            self.assertEqual(hook.main(['session-start', '--host', 'codex']), 0)
        self.assertEqual(out.getvalue(), '')

    def test_garbage_arguments_exit_zero(self):
        env = self.new_env()
        for args in ([], ['nonsense'], ['--host', 'nowhere'], ['session-start', '--host', 'nowhere', '--format', 'xml'], ['prompt', '--bogus']):
            with self.subTest(args=args):
                run('hook.py', args, 'not json', env)

    def test_unknown_events_run_only_extension_components(self):
        seen = []
        ext = types.SimpleNamespace(hook_components=lambda event, host: [lambda ctx: seen.append((ctx.event, ctx.host)) or 'IGNORED'])
        with mock.patch.object(memory_hooks, '_ext', ext), mock.patch.object(memory_hooks, '_loaded', True):
            out = io.StringIO()
            with mock.patch.object(sys, 'stdin', io.StringIO('{}')), mock.patch.object(sys, 'stdout', out):
                hook.main(['stop', '--host', 'codex'])
        self.assertEqual(seen, [('stop', 'codex')])
        self.assertEqual(out.getvalue(), '')


class ExtensionComponents(Base):
    def with_ext(self, **attrs):
        return mock.patch.object(memory_hooks, '_ext', types.SimpleNamespace(**attrs)), mock.patch.object(memory_hooks, '_loaded', True)

    def test_extension_components_are_added_around_the_builtin_ones(self):
        ext = dict(hook_components=lambda event, host: [
            {'name': 'late', 'run': lambda ctx: 'LATE'},
            {'name': 'early', 'run': lambda ctx: 'EARLY', 'where': 'first'},
            lambda ctx: None,
            'not a component', {'run': 'nope'}])
        p1, p2 = self.with_ext(**ext)
        with p1, p2, mock.patch.object(memory_boot, 'combined', return_value='BOOT'):
            self.assertEqual(hook.registered('session-start', 'codex'), ['early', 'conductor', 'memory_boot', 'upkeep', 'recall_index', 'late', '<lambda>'])
            texts = hook.collect('session-start', 'codex', 'claude', {'hook_event_name': 'SessionStart'})
        self.assertEqual(texts, ['EARLY', 'BOOT', 'LATE'])

    def test_extension_text_is_joined_with_a_blank_line_in_every_format(self):
        ext = dict(hook_components=lambda event, host: [{'name': 'rules', 'run': lambda ctx: 'RULES', 'where': 'first'}])
        p1, p2 = self.with_ext(**ext)
        with p1, p2, mock.patch.object(memory_boot, 'combined', return_value='BOOT'):
            for fmt, host in (('claude', 'claude-code'), ('claude', 'codex'), ('cursor', 'cursor'), ('antigravity', 'antigravity')):
                with self.subTest(fmt=fmt):
                    out = io.StringIO()
                    argv = ['session-start', '--host', host] + (['--format', fmt] if fmt != 'claude' else [])
                    with mock.patch.object(sys, 'stdin', io.StringIO(json.dumps({'hook_event_name': 'SessionStart'}))), mock.patch.object(sys, 'stdout', out):
                        hook.main(argv)
                    data = json.loads(out.getvalue())
                    text = (data['hookSpecificOutput']['additionalContext'] if fmt == 'claude' else
                            data['additional_context'] if fmt == 'cursor' else data['injectSteps'][0]['systemMessage']['systemMessage'])
                    self.assertEqual(text, 'RULES\n\nBOOT')

    def test_extension_prefix_before_the_data_wrap_matches_the_old_layout(self):
        # 外側のプラグインが、規則（データの囲みの外）を先頭に足すと、「規則 + 空行 + 記憶（囲み付き）」になる（これまでの work_memory_boot と同じ並び）
        ext = dict(hook_components=lambda event, host: [{'name': 'rules', 'run': lambda ctx: 'RULES', 'where': 'first'}])
        p1, p2 = self.with_ext(**ext)
        env = self.new_env()
        with p1, p2, mock.patch.dict(os.environ, {'WORK_AGENT_VAULT': str(self.vault), 'WORK_AGENT_CONFIG': env['WORK_AGENT_CONFIG']}):
            expected = 'RULES\n\n' + memory_boot.combined(host='antigravity', wrap=True)
            out = io.StringIO()
            with mock.patch.object(sys, 'stdin', io.StringIO('{}')), mock.patch.object(sys, 'stdout', out):
                hook.main(['session-start', '--host', 'antigravity', '--format', 'antigravity'])
        self.assertEqual(json.loads(out.getvalue())['injectSteps'][0]['systemMessage']['systemMessage'], expected)
        self.assertLess(expected.index('RULES'), expected.index(memory_boot.DATA_BEGIN))

    def test_extension_component_sees_context_and_validity(self):
        seen = []
        ext = dict(hook_components=lambda event, host: [lambda ctx: seen.append((ctx.event, ctx.host, ctx.fmt, ctx.valid, ctx.source)) or None])
        p1, p2 = self.with_ext(**ext)
        with p1, p2, mock.patch.object(memory_boot, 'combined', return_value='BOOT'):
            hook.collect('session-start', 'claude-code', 'claude', {'hook_event_name': 'SessionStart', 'source': 'resume'})
            hook.collect('session-start', 'claude-code', 'claude', {'hook_event_name': 'Stop'})
            hook.collect('session-start', 'cursor', 'cursor', None)
        self.assertEqual(seen, [('session-start', 'claude-code', 'claude', True, 'resume'), ('session-start', 'claude-code', 'claude', False, None),
                                ('session-start', 'cursor', 'cursor', True, None)])

    def test_failing_extension_is_ignored(self):
        def broken(event, host):
            raise RuntimeError('x')
        p1, p2 = self.with_ext(hook_components=broken)
        with p1, p2:
            self.assertEqual(hook.registered('prompt', 'codex'), ['memory_recall', 'backfill'])
        p1, p2 = self.with_ext(hook_components=lambda e, h: [lambda ctx: 1 / 0, lambda ctx: 'OK'])
        with p1, p2, mock.patch.object(memory_recall, 'recall_text', return_value=''):
            self.assertEqual(hook.collect('prompt', 'codex', 'claude', {'prompt': 'x'}), ['OK'])


# ---- 更新の試験: 前の版の定義ファイルとの比較 -------------------------------------------

EVENT_NAMES = {'SessionStart': 'session-start', 'sessionStart': 'session-start', 'UserPromptSubmit': 'prompt', 'SessionEnd': 'session-end'}
LAUNCHERS = ('python3 -X utf8', 'py -3 -X utf8', 'python -X utf8')


def commands_of(data, antigravity=False):
    """{イベント: [(matcher, command, timeout), …]}（定義ファイルの形の違いをならす）。"""
    found = {}
    if antigravity:
        for event, entries in data['one-memory'].items():
            found[event] = [(None, e['command'], e['timeout']) for e in entries]
        return found
    for event, groups in data['hooks'].items():
        found[event] = []
        for group in groups:
            if 'hooks' in group:
                found[event] += [(group.get('matcher'), h['command'], h['timeout']) for h in group['hooks']]
            else:
                found[event].append((group.get('matcher'), group['command'], group['timeout']))
    return found


def old_components(command, event):
    """前の版のコマンドが動かしていた部品の名前（registered() の名前）と、--host。"""
    found = re.search(r'scripts/(\w+)\.py"?\s*(.*?)\s*2>/dev/null', command)
    script, rest = found.group(1), found.group(2)
    host = re.search(r'--host (\S+)', rest)
    host = host.group(1) if host else 'claude-code'
    return script, host


REMOVED_EVENTS = {'SessionEnd'}       # 0.36.0 でメモリの点検（memory_hook）と一緒に外したイベントと部品
REMOVED_COMPONENTS = {'memory_hook'}


class UpgradeFromPreviousHooks(unittest.TestCase):
    CASES = (('hooks/hooks.json', PREVIOUS_CLAUDE, False), ('hooks/codex.json', PREVIOUS_CODEX, False),
             ('hooks/cursor.json', PREVIOUS_CURSOR, False), ('hooks.json', PREVIOUS_ANTIGRAVITY, True))

    def load(self, relative):
        return json.loads((ROOT / relative).read_text(encoding='utf-8'))

    def test_every_event_registers_exactly_one_hook_entry_command(self):
        for relative, previous, anti in self.CASES:
            with self.subTest(relative):
                new = commands_of(self.load(relative), anti)
                old = commands_of(json.loads(previous), anti)
                self.assertEqual(set(new), set(old) - REMOVED_EVENTS)   # 外したイベントのほかは、増えも減りもしない
                for event, entries in new.items():
                    self.assertEqual(len(entries), 1, (relative, event))
                    self.assertEqual(entries[0][1].count('hook.py'), 3, entries[0][1])   # 3つの起動の言い方（python3・py -3・python）が、1つの入口を呼ぶ
                    self.assertNotRegex(entries[0][1], r'memory_(boot|recall|hook)\.py')

    def test_no_event_lost_a_component(self):
        for relative, previous, anti in self.CASES:
            with self.subTest(relative):
                new = commands_of(self.load(relative), anti)
                old = commands_of(json.loads(previous), anti)
                for event, entries in old.items():
                    if event in REMOVED_EVENTS:
                        continue
                    command = new[event][0][1]
                    name = EVENT_NAMES[event]
                    self.assertRegex(command, r'hook\.py" ?%s' % name if not anti else r'hook\.py %s' % name)
                    for _matcher, old_command, _timeout in entries:
                        component, host = old_components(old_command, event)
                        if component in REMOVED_COMPONENTS:
                            continue
                        self.assertIn('--host %s' % host, command, (relative, event))
                        self.assertIn(component, hook.registered(name, host), (relative, event, component))

    def test_matchers_timeouts_and_launcher_chain_are_kept(self):
        for relative, previous, anti in self.CASES:
            with self.subTest(relative):
                new = commands_of(self.load(relative), anti)
                old = commands_of(json.loads(previous), anti)
                for event, entries in old.items():
                    if event in REMOVED_EVENTS:
                        continue
                    matchers = [m for m, _c, _t in entries if m]
                    self.assertEqual(new[event][0][0], matchers[0] if matchers else None)
                    # 元の matcher は、いちばん広いものを残す
                    if matchers:
                        self.assertEqual(new[event][0][0], max(matchers, key=len))
                    self.assertEqual(new[event][0][2], max(t for _m, _c, t in entries))
                    command = new[event][0][1]
                    self.assertTrue(command.index(LAUNCHERS[0]) < command.index(LAUNCHERS[1]) < command.index(LAUNCHERS[2]))
                    self.assertEqual(command.rstrip().rsplit('|| ', 1)[1], entries[0][1].rstrip().rsplit('|| ', 1)[1])   # 失敗のときの終わり方（true / echo {}）

    def test_the_embedded_previous_files_are_the_old_shape(self):
        self.assertEqual(len(commands_of(json.loads(PREVIOUS_CLAUDE))['SessionStart']), 2)
        self.assertIn('memory_boot.py', PREVIOUS_CODEX)
        self.assertNotRegex(PREVIOUS_CLAUDE + PREVIOUS_CODEX + PREVIOUS_CURSOR + PREVIOUS_ANTIGRAVITY, r'/hook\.py')

    def test_hook_entry_is_inside_the_plugin_root(self):
        for relative, root in (('hooks/hooks.json', '${CLAUDE_PLUGIN_ROOT}'), ('hooks/codex.json', '${PLUGIN_ROOT}'), ('hooks/cursor.json', '${CURSOR_PLUGIN_ROOT}')):
            for event, entries in commands_of(self.load(relative)).items():
                self.assertEqual(entries[0][1].count('"%s/scripts/hook.py"' % root), 3, (relative, event))


if __name__ == '__main__':
    unittest.main()
