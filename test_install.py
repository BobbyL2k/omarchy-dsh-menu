"""Configuration, installer synchronization, and helper integration tests."""
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

import install
from dsh_config import config_dir, load_runtime, normalize, read_json, targets


def configuration(home):
    # `research` opts into a managed DSH service (workdir only, so the
    # SVC-001 default command/env apply); `development` stays unmanaged.
    return normalize({'npx': '/usr/bin/true', 'local': {'port': 4080, 'workdir': str(home / 'Projects')},
        'remotes': {'development': {'label': 'Development', 'ssh_host': 'dev-server', 'local_port': 4081},
                    'research': {'label': 'GPU Research', 'ssh_host': 'research-server', 'local_port': 4082, 'remote_port': 5080,
                                 'dsh_service': {'workdir': '/srv/research'}}}}, home)


class Manager:
    def __init__(self, running=(), enabled=()):
        self.running = set(running)
        self.enabled = set(enabled)
        self.calls = []

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        action = command[2]
        units = [arg for arg in command[3:] if not arg.startswith('-')]
        status = 0
        if action == 'is-active':
            status = 0 if units[0] in self.running else 3
        elif action == 'is-enabled':
            status = 0 if units[0] in self.enabled else 1
        elif action == 'stop':
            self.running.difference_update(units)
        elif action == 'start':
            self.running.update(units)
        elif action == 'disable':
            self.enabled.difference_update(units)
        output = ('enabled' if units[0] in self.enabled else 'static') if action == 'is-enabled' else ''
        return subprocess.CompletedProcess(command, status, stdout=output)

    def mutations(self):
        return [command for command in self.calls if command[2] not in ('is-active', 'is-enabled')]


def helper(name):
    loader = importlib.machinery.SourceFileLoader('test_' + name.replace('-', '_'), str(install.SOURCE / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class ConfigTests(unittest.TestCase):
    def test_multiple_targets_and_zero_remotes(self):
        settings = configuration(Path('/home/example'))
        self.assertEqual(list(targets(settings)), ['local', 'development', 'research'])
        self.assertEqual(targets(settings)['research']['label'], 'GPU Research')
        self.assertEqual(list(targets(normalize({'remotes': {}}))), ['local'])

    def test_legacy_flat_configuration_migrates_without_losing_connection(self):
        settings = normalize({'ssh_host': 'existing-server', 'local_port': 4080, 'tunnel_port': 4181,
                              'remote_port': 5080, 'workdir': '/home/example/Work', 'npx': '/usr/bin/true'})
        self.assertEqual(settings['local']['port'], 4080)
        self.assertEqual(settings['local']['workdir'], '/home/example/Work')
        self.assertEqual(settings['remotes']['remote']['ssh_host'], 'existing-server')
        self.assertEqual(settings['remotes']['remote']['local_port'], 4181)
        self.assertEqual(settings['remotes']['remote']['remote_port'], 5080)

    def test_invalid_ids_ports_fields_and_colors_are_rejected(self):
        for remote in ({'local': {'ssh_host': 'server', 'local_port': 4181}},
                       {'../escape': {'ssh_host': 'server', 'local_port': 4181}},
                       {'a': {'ssh_host': 'server', 'local_port': 3080}},
                       {'a': {'ssh_host': 'server', 'local_port': True}},
                       {'a': {'ssh_host': '-oProxyCommand=bad', 'local_port': 4181}},
                       {'a': {'ssh_host': 'server', 'local_port': 4181, 'color': 'red;display:none'}},
                       {'a': {'ssh_host': 'server', 'local_port': 4181, 'typo': 1}},
                       {'a': {'ssh_host': 'server', 'local_port': 4181}, 'b': {'ssh_host': 'other', 'local_port': 4181}}):
            with self.subTest(remote=remote), self.assertRaises(ValueError):
                normalize({'remotes': remote})
        with self.assertRaises(ValueError):
            normalize({'local': {'workdir': 'relative/path'}})
        with self.assertRaises(ValueError):
            normalize({'version': 99})
        with self.assertRaises(ValueError):
            normalize({'version': 2.0})
        with self.assertRaises(ValueError):
            normalize({'npx': False})

    def test_dsh_service_block_validation_defaults_and_exposure(self):
        """SVC-001/TEST-003 — the optional block validates, defaults, and reaches targets()."""
        home = Path('/home/example')
        # Absent -> unmanaged; targets() exposes None and no fixed key breaks.
        settings = configuration(home)
        self.assertIsNone(targets(settings)['development']['service'])
        self.assertIsNone(targets(settings)['local']['service'])
        # Defaulted command carries the remote's own remote_port (5080) and
        # the telemetry env ships ONLY with the defaulted command (SVC-001).
        service = targets(settings)['research']['service']
        self.assertEqual(service['command'], ['npx', '--offline', '--yes', '@deepseek-ai/dsh', 'web',
                                              '--host', '127.0.0.1', '--port', '5080', '--no-open'])
        self.assertEqual(service['env'], {'DSH_TELEMETRY_DISABLED': '1'})
        self.assertEqual(service['workdir'], '/srv/research')
        self.assertEqual(service['unit'], 'dsh-research.service')
        # Explicit command -> env defaults to {} (the user's command may set
        # its own environment); workdir absent -> None.
        explicit = normalize({'remotes': {'lab': {'ssh_host': 'h', 'local_port': 4090, 'dsh_service':
                                                  {'command': ['my-dsh', 'web', '--port', '4321']}}}}, home)
        block = targets(explicit)['lab']['service']
        self.assertEqual(block['command'], ['my-dsh', 'web', '--port', '4321'])
        self.assertEqual(block['env'], {})
        self.assertIsNone(block['workdir'])
        # An explicit empty env object is accepted and kept.
        kept = normalize({'remotes': {'lab': {'ssh_host': 'h', 'local_port': 4090, 'dsh_service':
                                              {'command': ['x'], 'env': {'A': 'b'}}}}}, home)
        self.assertEqual(targets(kept)['lab']['service']['env'], {'A': 'b'})
        # Bad types / unknown keys are rejected naming the remote and key.
        # (An EMPTY block is valid: all keys are optional -> SVC-001 defaults.)
        for bad in ({'dsh_service': 'npx web'}, {'dsh_service': []},
                    {'dsh_service': {'command': []}}, {'dsh_service': {'command': ['x', '  ']}},
                    {'dsh_service': {'command': 'x'}}, {'dsh_service': {'command': ['x'], 'env': {'A': 1}}},
                    {'dsh_service': {'command': ['x'], 'env': []}},
                    {'dsh_service': {'workdir': 'relative/path'}}, {'dsh_service': {'cmd': ['x']}},
                    {'dsh_service': {'command': ['x'], 'Unit': 'evil'}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize({'remotes': {'lab': {'ssh_host': 'h', 'local_port': 4090, **bad}}}, home)
        # Round-tripping normalized settings (the runtime.json reload path)
        # keeps the block, so load_runtime needs no fixed-key assumptions.
        self.assertEqual(normalize(settings, home), settings)

    def test_duplicate_config_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            path.write_text('{"remotes": {}, "remotes": {}}')
            with self.assertRaises(ValueError):
                read_json(path)

    def test_desired_edits_do_not_change_runtime_until_reinstall(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            settings = configuration(home)
            install.apply_plan(install.build_plan(home, settings))
            (config_dir(home) / 'config.json').write_text('{"remotes":{}}')
            self.assertIn('research', load_runtime(home)['remotes'])
            settings = normalize(read_json(config_dir(home) / 'config.json'), home)
            install.apply_plan(install.build_plan(home, settings))
            self.assertEqual(load_runtime(home)['remotes'], {})


class InstallTests(unittest.TestCase):
    def test_local_service_disables_dsh_telemetry(self):
        home = Path('/home/example')
        plan = install.build_plan(home, configuration(home))
        unit = plan[home / '.config/systemd/user' / 'dsh-local.service']
        self.assertIn('Environment="DSH_TELEMETRY_DISABLED=1"\n', unit)
        self.assertNotIn('DSH_TELEMETRY_DISABLED', plan[home / '.config/systemd/user' / 'dsh-tunnel-research.service'])

    def test_startup_menu_and_units_for_each_target(self):
        home = Path('/home/example')
        settings = configuration(home)
        entries = install.menu_entries(home, settings)
        plan = install.build_plan(home, settings)
        for target_id, target in targets(settings).items():
            with self.subTest(target=target_id):
                unit = target['unit']
                self.assertEqual(entries[f'dsh.{target_id}.enable']['when'],
                                 f'! systemctl --user is-enabled --quiet {unit}')
                self.assertEqual(entries[f'dsh.{target_id}.disable']['when'],
                                 f'systemctl --user is-enabled --quiet {unit}')
                self.assertIn('[Install]\nWantedBy=default.target', plan[home / '.config/systemd/user' / unit])

    def test_update_entry_is_local_only(self):
        home = Path('/home/example')
        entries = install.menu_entries(home, configuration(home))
        self.assertEqual(entries['dsh.local.update'],
                         {'label': 'Update DSH', 'action': '/home/example/.local/bin/dsh-control local update'})
        self.assertEqual([key for key in entries if key.endswith('.update')], ['dsh.local.update'])
        self.assertIn('dsh.local.update', install.menu_entries(home, normalize({'npx': '/usr/bin/true'}, home)))

    def test_login_entry_is_remote_only(self):
        """AUTH-001/D-005/D-006 — one 'Enter login token' row per remote, none for local."""
        home = Path('/home/example')
        entries = install.menu_entries(home, configuration(home))
        self.assertEqual(entries['dsh.research.login'],
                         {'label': 'Enter login token', 'action': '/home/example/.local/bin/dsh-control research login'})
        self.assertEqual(entries['dsh.development.login'],
                         {'label': 'Enter login token', 'action': '/home/example/.local/bin/dsh-control development login'})
        self.assertNotIn('dsh.local.login', entries)
        self.assertEqual(sorted(key for key in entries if key.endswith('.login')),
                         ['dsh.development.login', 'dsh.research.login'])
        # SVC-003/TEST-003: the two service rows exist only on the managed
        # remote (research), never on an unmanaged remote or local.
        self.assertEqual([key for key in entries if key.startswith('dsh.development.')
                          and (key.endswith('.stop-service') or key.endswith('.service-logs'))], [])
        self.assertEqual([key for key in entries if key.startswith('dsh.local.')
                          and (key.endswith('.stop-service') or key.endswith('.service-logs'))], [])
        # Whole remote submenu, so a silent extra field on the new row is caught.
        control = '/home/example/.local/bin/dsh-control'
        self.assertEqual([key for key in entries if key.startswith('dsh.research.')],
                         ['dsh.research.open', 'dsh.research.start', 'dsh.research.stop', 'dsh.research.logs',
                          'dsh.research.login', 'dsh.research.stop-service', 'dsh.research.service-logs',
                          'dsh.research.enable', 'dsh.research.disable'])
        self.assertEqual({key: entries[key] for key in ('dsh.research', 'dsh.research.open', 'dsh.research.start',
                                                        'dsh.research.stop', 'dsh.research.logs', 'dsh.research.login',
                                                        'dsh.research.stop-service', 'dsh.research.service-logs')},
                         {'dsh.research': {'label': 'GPU Research',
                                           'checked': 'systemctl --user is-active --quiet dsh-tunnel-research.service'},
                          'dsh.research.open': {'label': 'Open webapp', 'action': f'{control} research open'},
                          'dsh.research.start': {'label': 'Start tunnel', 'action': f'{control} research start'},
                          'dsh.research.stop': {'label': 'Stop tunnel', 'action': f'{control} research stop'},
                          'dsh.research.logs': {'label': 'Logs', 'action': f'{control} research logs'},
                          'dsh.research.login': {'label': 'Enter login token', 'action': f'{control} research login'},
                          'dsh.research.stop-service': {'label': 'Stop DSH service',
                                                        'action': f'{control} research stop-service'},
                          'dsh.research.service-logs': {'label': 'Service logs',
                                                        'action': f'{control} research service-logs'}})

    def test_jsonc_merge_preserves_unrelated_strings_and_comments(self):
        original = '''{
 // Keep personal shortcuts.
 "personal": {"label": "Notes // really", "action": "open https://example.org/a,b"},
 "dsh": {"label": "Old"},
 "dsh.old.open": {"action": "old command"},
 "other": {"nested": [1, 2,],},
}'''
        home = Path('/home/another user')
        entries = install.menu_entries(home, configuration(home))
        merged = install.update_menu(original, entries)
        parsed = json.loads(install.clean_jsonc(merged))
        self.assertIn('// Keep personal shortcuts.', merged)
        self.assertEqual(parsed['personal']['action'], 'open https://example.org/a,b')
        self.assertEqual(parsed['personal']['label'], 'Notes // really')
        self.assertEqual(parsed['other'], {'nested': [1, 2]})
        self.assertNotIn('dsh.old.open', parsed)
        self.assertEqual(install.update_menu(merged, entries), merged)
        self.assertEqual(shlex.split(entries['dsh.research.open']['action']),
                         ['/home/another user/.local/bin/dsh-control', 'research', 'open'])

    def test_merge_empty_and_last_members(self):
        entries = install.menu_entries(Path('/home/example'), normalize({}))
        for original in ('{}', '{"personal": 1}', '{"dsh": {}}', '{"dsh":{},"personal":1}', '{"personal":1,"dsh":{}}'):
            with self.subTest(original=original):
                result = json.loads(install.clean_jsonc(install.update_menu(original, entries)))
                self.assertEqual(result['dsh'], entries['dsh'])
                if 'personal' in original:
                    self.assertEqual(result['personal'], 1)

    def test_generation_is_portable_and_reinstallation_is_noop(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / 'another user'
            settings = configuration(home)
            manager = Manager()
            plan = install.build_plan(home, settings)
            updated, _, _ = install.sync_install(home, plan, runner=manager)
            self.assertTrue(all(path.is_relative_to(home) for path in updated))
            self.assertEqual(manager.running, set())
            self.assertTrue((home / '.local/bin/dsh-control').stat().st_mode & 0o111)
            self.assertTrue((home / '.local/bin/dsh_config.py').exists())
            units = home / '.config/systemd/user'
            self.assertIn('WorkingDirectory=' + settings['local']['workdir'] + '\n', (units / 'dsh-local.service').read_text())
            self.assertIn('127.0.0.1:4082:localhost:5080', (units / 'dsh-tunnel-research.service').read_text())
            self.assertIn('ExecStartPre=/usr/bin/echo "Forwarding 127.0.0.1:4082 to research-server localhost:5080"\n',
                          (units / 'dsh-tunnel-research.service').read_text())
            mapping = (home / '.config/dsh-webapps/labels/targets.js').read_text()
            self.assertIn('GPU Research', mapping)
            self.assertIn('"4082"', mapping)
            manager.calls.clear()
            updated, removed, restarted = install.sync_install(home, install.build_plan(home, settings), runner=manager)
            self.assertEqual((updated, removed, restarted), ([], set(), set()))
            self.assertEqual(manager.mutations(), [])

    def test_remove_one_remote_stops_only_its_service_and_keeps_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            settings = configuration(home)
            install.apply_plan(install.build_plan(home, settings))
            manager = Manager({'dsh-local.service', 'dsh-tunnel-development.service', 'dsh-tunnel-research.service'}, {'dsh-tunnel-research.service'})
            del settings['remotes']['research']
            units = home / '.config/systemd/user'
            unrelated = units / 'dsh-tunnel-unrelated.service'
            unrelated.write_text('Not managed by the app')
            _, removed, _ = install.sync_install(home, install.build_plan(home, settings), runner=manager)
            self.assertEqual(removed, {'dsh-tunnel-research.service'})
            self.assertEqual(manager.running, {'dsh-local.service', 'dsh-tunnel-development.service'})
            self.assertFalse((units / 'dsh-tunnel-research.service').exists())
            self.assertNotIn('dsh-tunnel-research.service', manager.enabled)
            self.assertTrue(list(units.glob('dsh-tunnel-research.service.bak.*')))
            self.assertTrue(unrelated.exists())
            self.assertNotIn('dsh.research', json.loads(install.clean_jsonc((home / '.config/omarchy/extensions/omarchy-menu.jsonc').read_text())))

    def test_changed_running_remote_restarts_but_stopped_remote_stays_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            settings = configuration(home)
            install.apply_plan(install.build_plan(home, settings))
            settings['remotes']['development']['remote_port'] = 5081
            settings['remotes']['research']['remote_port'] = 5082
            manager = Manager({'dsh-tunnel-development.service'})
            _, _, restarted = install.sync_install(home, install.build_plan(home, settings), runner=manager)
            self.assertEqual(restarted, {'dsh-tunnel-development.service'})
            self.assertEqual(manager.running, {'dsh-tunnel-development.service'})

    def test_port_swap_stops_both_before_starting_either(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            settings = configuration(home)
            install.apply_plan(install.build_plan(home, settings))
            a, b = settings['remotes'].values()
            a['local_port'], b['local_port'] = b['local_port'], a['local_port']
            manager = Manager({'dsh-tunnel-development.service', 'dsh-tunnel-research.service'})
            install.sync_install(home, install.build_plan(home, settings), runner=manager)
            operations = manager.mutations()
            self.assertEqual(operations[0][2], 'stop')
            self.assertEqual(set(operations[0][3:]), manager.running)
            self.assertEqual(operations[-1][2], 'start')

    def test_label_only_change_does_not_restart_service(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            settings = configuration(home)
            install.apply_plan(install.build_plan(home, settings))
            settings['remotes']['research']['label'] = 'New label'
            manager = Manager({'dsh-tunnel-research.service'})
            _, _, restarted = install.sync_install(home, install.build_plan(home, settings), runner=manager)
            self.assertEqual(restarted, set())
            self.assertFalse(any(call[2] in ('stop', 'start') for call in manager.calls))

    def test_legacy_unit_migration_transfers_running_state(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            units = home / '.config/systemd/user'
            units.mkdir(parents=True)
            old = units / 'dsh-tunnel-retired.service'
            old.write_text('[Unit]\nDescription=DeepSeek Harness SSH tunnel\n')
            extension = home / '.config/omarchy/extensions/omarchy-menu.jsonc'
            extension.parent.mkdir(parents=True)
            extension.write_text(json.dumps({'dsh.remote': {'checked': 'systemctl --user is-active --quiet dsh-tunnel-retired.service'}}))
            settings = normalize({'npx': '/usr/bin/true', 'ssh_host': 'existing-server'}, home)
            manager = Manager({'dsh-tunnel-retired.service'})
            install.sync_install(home, install.build_plan(home, settings), migrate=True, runner=manager)
            self.assertEqual(manager.running, {'dsh-tunnel-remote.service'})
            self.assertFalse(old.exists())

    def test_unmanaged_collision_is_rejected_without_stopping_services(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            units = home / '.config/systemd/user'
            units.mkdir(parents=True)
            (units / 'dsh-local.service').write_text('[Unit]\nDescription=Unrelated user service\n')
            manager = Manager({'dsh-local.service'})
            with self.assertRaises(ValueError):
                install.sync_install(home, install.build_plan(home, configuration(home)), runner=manager)
            self.assertEqual(manager.calls, [])

    def test_invalid_menu_is_rejected_before_any_write(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            path = home / '.config/omarchy/extensions/omarchy-menu.jsonc'
            path.parent.mkdir(parents=True)
            path.write_text('{ invalid')
            with self.assertRaises(ValueError):
                install.build_plan(home, configuration(home))
            self.assertFalse((config_dir(home) / 'runtime.json').exists())


class HelperTests(unittest.TestCase):
    def test_enable_disable_only_change_named_target_startup(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            control = helper('dsh-control')
            with patch.dict('os.environ', {'HOME': str(home)}), patch.object(control, 'run') as run, patch.object(control, 'notify'):
                for action in ('enable', 'disable'):
                    with patch('sys.argv', ['dsh-control', 'research', action]):
                        control.main()
                    run.assert_called_with('systemctl', '--user', action, 'dsh-tunnel-research.service')
            self.assertEqual(run.call_count, 2)

    def test_webapp_token_uses_target_port_and_encodes_query_characters(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            webapp = helper('dsh-webapp')
            with patch.dict('os.environ', {'HOME': str(home)}), patch.object(webapp, 'seed_login'), patch.object(webapp.os, 'execvp') as execute:
                for target, port in (('local', 4080), ('research', 4082)):
                    with self.subTest(target=target), patch('sys.argv', ['dsh-webapp', target, 'abc+def/ghi==&other=#%']):
                        webapp.main()
                        self.assertIn(f'--app=http://localhost:{port}/?token=abc%2Bdef%2Fghi%3D%3D%26other%3D%23%25', execute.call_args.args[1])

    def test_webapp_rejects_invalid_inputs_without_launching(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            webapp = helper('dsh-webapp')
            with patch.dict('os.environ', {'HOME': str(home)}), patch.object(webapp, 'seed_login'), patch.object(webapp.os, 'execvp') as execute:
                # 'http://127.0.0.1:3080/?token=test' left this list on purpose:
                # D-001 makes a pasted login URL valid whatever port it came
                # from; see test_webapp_pasted_login_url_keeps_only_the_token.
                for value in ('', ' ', 'token\n', 'https://localhost:4082/?token=test',
                              'http://example.com:4082/?token=test',
                              'http://user:pass@localhost:4082/', '//localhost:4082/', 'javascript:alert(1)',
                              'http://localhost:4082/?token=', 'http://localhost:4082/?token=%20x',
                              'http://localhost:4082/?token=%0A'):
                    with self.subTest(value=value), patch('sys.argv', ['dsh-webapp', 'research', value]):
                        with self.assertRaises(SystemExit):
                            webapp.main()
                execute.assert_not_called()

    def test_stop_targets_only_the_named_remote(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            control = helper('dsh-control')
            with patch.dict('os.environ', {'HOME': str(home)}), patch.object(control, 'run') as run, patch.object(control, 'notify'):
                with patch('sys.argv', ['dsh-control', 'research', 'stop']):
                    control.main()
                run.assert_called_once_with('systemctl', '--user', 'stop', 'dsh-tunnel-research.service')

    def test_webapp_rejects_other_targets_url_and_accepts_its_own(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            webapp = helper('dsh-webapp')
            with patch.dict('os.environ', {'HOME': str(home)}), patch.object(webapp, 'seed_login'), patch.object(webapp.os, 'execvp') as execute:
                with patch('sys.argv', ['dsh-webapp', 'research', 'http://localhost:4081/']):
                    with self.assertRaises(SystemExit):
                        webapp.main()
                execute.assert_not_called()
                with patch('sys.argv', ['dsh-webapp', 'research', 'http://localhost:4082/']):
                    webapp.main()
                self.assertIn('--app=http://localhost:4082/', execute.call_args.args[1])
                # D-001/AUTH-003: a token-carrying URL now reduces to the
                # target's own origin, so a 127.0.0.1 form launches the
                # localhost URL rather than being launched verbatim.
                with patch('sys.argv', ['dsh-webapp', 'research', 'http://127.0.0.1:4082/?token=test']):
                    webapp.main()
                self.assertIn('--app=http://localhost:4082/?token=test', execute.call_args.args[1])

    def test_webapp_pasted_login_url_keeps_only_the_token(self):
        """AUTH-003/D-001/TEST-002 — a pasted remote login URL contributes only its token."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            webapp = helper('dsh-webapp')
            token = 'HUvhKfO0jM2VWHrihQAYuORmrg5K57H7AaPUEJvtreI'
            with patch.dict('os.environ', {'HOME': str(home)}), patch.object(webapp, 'seed_login'), patch.object(webapp.os, 'execvp') as execute:
                # research is 4082; 3080 is the remote's own listener port and
                # must be discarded, never required to match.
                for value in (token, f'http://127.0.0.1:3080/?token={token}', f'http://localhost:4081/?token={token}'):
                    with self.subTest(value=value), patch('sys.argv', ['dsh-webapp', 'research', value]):
                        webapp.main()
                    self.assertIn(f'--app=http://localhost:4082/?token={token}', execute.call_args.args[1])
                # A token whose characters need escaping round-trips correctly
                # through decode-then-re-encode (TEST-002: % + / =).
                pasted = 'http://127.0.0.1:3080/?token=ab%25cd%2Bef%2Fgh%3D%3D'
                with patch('sys.argv', ['dsh-webapp', 'research', pasted]):
                    webapp.main()
                self.assertIn('--app=http://localhost:4082/?token=ab%25cd%2Bef%2Fgh%3D%3D', execute.call_args.args[1])
                # The port of a URL copied from ANOTHER target (development is
                # 4081) still launches on this target's port.
                with patch('sys.argv', ['dsh-webapp', 'development', f'http://localhost:4082/?token={token}']):
                    webapp.main()
                self.assertIn(f'--app=http://localhost:4081/?token={token}', execute.call_args.args[1])

    def login_control(self, home):
        """Loaded dsh-control for an applied test configuration."""
        install.apply_plan(install.build_plan(home, configuration(home)))
        return helper('dsh-control')

    def test_login_opens_webapp_after_token_accepted(self):
        """AUTH-002/005/005a — tunnel first, probe 303, then launch with the bare token."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            token = 'HUvhKfO0jM2VWHrihQAYuORmrg5K57H7AaPUEJvtreI'
            # Both accepted paste forms must reach the launcher as the bare token.
            for entered in (token, f'http://127.0.0.1:3080/?token={token}'):
                with self.subTest(entered=entered), patch.dict('os.environ', {'HOME': str(home)}), \
                        patch.object(control, 'start') as start, \
                        patch.object(control, '_prompt_for_token', return_value=entered) as prompt, \
                        patch.object(control, '_token_accepted', return_value=303) as probe, \
                        patch.object(control.subprocess, 'Popen') as popen, \
                        patch.object(control, 'notify') as notify, \
                        patch('sys.argv', ['dsh-control', 'research', 'login']):
                    control.main()
                start.assert_called_once_with('research')
                prompt.assert_called_once_with('GPU Research')
                probe.assert_called_once_with(4082, token)
                # Popen argv carries the REDUCED bare token (AUTH-005/D-004); dsh-webapp rebuilds the URL.
                self.assertEqual(popen.call_args.args[0], [str(home / '.local/bin/dsh-webapp'), 'research', token])
                self.assertIn('GPU Research login opened.', notify.call_args.args[0])

    def test_login_cancel_launches_nothing(self):
        """AUTH-002 — an empty entry is a clean cancel: notify, no window."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'start'), \
                    patch.object(control, '_prompt_for_token', return_value=''), \
                    patch.object(control, '_token_accepted') as probe, \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify') as notify, \
                    patch('sys.argv', ['dsh-control', 'research', 'login']):
                control.main()
            probe.assert_not_called()
            popen.assert_not_called()
            self.assertEqual(notify.call_args.args[0], 'Login cancelled.')

    def test_login_dialog_cancel_launches_nothing(self):
        """AUTH-002/004 — zenity Cancel (nonzero exit) is a clean cancel too."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            # DISPLAY set: zenity is USABLE here, so a nonzero exit is a Cancel.
            with patch.dict('os.environ', {'HOME': str(home), 'DISPLAY': ':0'}), \
                    patch.object(control, 'start'), \
                    patch.object(control.shutil, 'which', return_value='/usr/bin/zenity'), \
                    patch.object(control.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)), \
                    patch.object(control, '_token_accepted') as probe, \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify') as notify, \
                    patch('sys.argv', ['dsh-control', 'research', 'login']):
                control.main()
            probe.assert_not_called()
            popen.assert_not_called()
            self.assertEqual(notify.call_args.args[0], 'Login cancelled.')

    def test_login_rejected_token_notifies_without_launching(self):
        """AUTH-005a/SEC-003 — a 401 notifies rejection; the token reaches no message."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            token = 'SECRET-TOKEN-DO-NOT-LEAK'
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'start'), \
                    patch.object(control, '_prompt_for_token', return_value=token), \
                    patch.object(control, '_token_accepted', return_value=401), \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify') as notify, \
                    patch('sys.argv', ['dsh-control', 'research', 'login']):
                control.main()
            popen.assert_not_called()
            self.assertIn('GPU Research: DSH rejected the token.', notify.call_args.args[0])
            # SEC-003: the token string appears in no notification at all.
            for call in notify.call_args_list:
                self.assertNotIn(token, ' '.join(str(arg) for arg in call.args))
                self.assertNotIn(token, ' '.join(str(arg) for arg in call.kwargs.values()))

    def test_login_unreachable_dsh_notifies_distinct_message(self):
        """AUTH-005a — a network error after the tunnel check gets its own message."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            token = 'SECRET-TOKEN-DO-NOT-LEAK'
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'start'), \
                    patch.object(control, '_prompt_for_token', return_value=token), \
                    patch.object(control, '_token_accepted', side_effect=urllib.error.URLError('refused')), \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify') as notify, \
                    patch('sys.argv', ['dsh-control', 'research', 'login']):
                control.main()
            popen.assert_not_called()
            self.assertIn('Could not reach DSH on GPU Research (port 4082)', notify.call_args.args[0])
            for call in notify.call_args_list:
                self.assertNotIn(token, ' '.join(str(arg) for arg in call.args))

    def test_login_garbage_input_notifies_without_launching(self):
        """AUTH-003 — input that is neither token nor login URL never reaches a probe or window."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'start'), \
                    patch.object(control, '_prompt_for_token', return_value='http://evil.example/?token=x'), \
                    patch.object(control, '_token_accepted') as probe, \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify') as notify, \
                    patch('sys.argv', ['dsh-control', 'research', 'login']):
                control.main()
            probe.assert_not_called()
            popen.assert_not_called()
            self.assertTrue(notify.called)

    def test_local_login_is_refused(self):
        """AUTH-006/D-005 — local logs in through its journal URL, never a token prompt."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            with patch.dict('os.environ', {'HOME': str(home)}), patch.object(control, 'notify'), \
                    patch('sys.argv', ['dsh-control', 'local', 'login']):
                with self.assertRaises(RuntimeError):
                    control.main()

    def test_login_without_zenity_or_terminal_fails_actionably(self):
        """AUTH-004 — no zenity and no tty: one actionable error, nothing launched."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'start') as start, \
                    patch.object(control.shutil, 'which', return_value=None), \
                    patch.object(control.sys.stdin, 'isatty', return_value=False), \
                    patch.object(control, 'notify'), \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch('sys.argv', ['dsh-control', 'research', 'login']):
                with self.assertRaises(RuntimeError) as caught:
                    control.main()
            start.assert_called_once_with('research')
            popen.assert_not_called()
            message = str(caught.exception)
            # Wording must hold for BOTH causes: zenity missing OR display-less.
            self.assertIn('unavailable', message)
            self.assertIn('terminal', message)

    def test_login_without_graphical_session_or_terminal_fails_actionably(self):
        """AUTH-004 — zenity installed but no DISPLAY/WAYLAND_DISPLAY and no tty:
        the unusable dialog is never spawned; one actionable error instead."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            # clear=True guarantees no inherited DISPLAY/WAYLAND_DISPLAY leaks in.
            with patch.dict('os.environ', {'HOME': str(home)}, clear=True), \
                    patch.object(control, 'start') as start, \
                    patch.object(control.shutil, 'which', return_value='/usr/bin/zenity'), \
                    patch.object(control.subprocess, 'run') as run, \
                    patch.object(control.sys.stdin, 'isatty', return_value=False), \
                    patch.object(control, 'notify'), \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch('sys.argv', ['dsh-control', 'research', 'login']):
                with self.assertRaises(RuntimeError) as caught:
                    control.main()
            start.assert_called_once_with('research')
            # The broken dialog must be decided unusable BEFORE spawning: a
            # display-less zenity exits 1, indistinguishable from a real Cancel.
            run.assert_not_called()
            popen.assert_not_called()
            message = str(caught.exception)
            # The message must not claim zenity is "not installed" here (AUTH-004).
            self.assertIn('unavailable', message)
            self.assertIn('terminal', message)

    def test_login_falls_back_to_hidden_terminal_read(self):
        """AUTH-004/D-003 tier b — a tty gets getpass, never plain stdin and never
        a display-less zenity (installed or not)."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            token = 'HUvhKfO0jM2VWHrihQAYuORmrg5K57H7AaPUEJvtreI'
            # (a) no zenity at all; (b) zenity installed but no graphical session.
            for zenity in (None, '/usr/bin/zenity'):
                with self.subTest(zenity=zenity), \
                        patch.dict('os.environ', {'HOME': str(home)}, clear=True), \
                        patch.object(control, 'start'), \
                        patch.object(control.shutil, 'which', return_value=zenity), \
                        patch.object(control.subprocess, 'run') as run, \
                        patch.object(control.sys.stdin, 'isatty', return_value=True), \
                        patch.object(control.getpass, 'getpass', return_value=token) as getpass_read, \
                        patch.object(control, '_token_accepted', return_value=303), \
                        patch.object(control.subprocess, 'Popen') as popen, \
                        patch.object(control, 'notify'), \
                        patch('sys.argv', ['dsh-control', 'research', 'login']):
                    control.main()
                getpass_read.assert_called_once()
                run.assert_not_called()
                self.assertEqual(popen.call_args.args[0][-1], token)

    def test_login_token_never_reaches_argv_or_messages(self):
        """SEC-003 — the secret prompt passes only labels to zenity, never the token."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.login_control(home)
            token = 'SECRET-TOKEN-DO-NOT-LEAK'
            completed = subprocess.CompletedProcess([], 0, stdout=token + '\n')
            # DISPLAY set so the zenity tier is chosen (AUTH-004 gating).
            with patch.dict('os.environ', {'HOME': str(home), 'DISPLAY': ':0'}), \
                    patch.object(control, 'start'), \
                    patch.object(control.shutil, 'which', return_value='/usr/bin/zenity'), \
                    patch.object(control.subprocess, 'run', return_value=completed) as run, \
                    patch.object(control, '_token_accepted', return_value=303), \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify') as notify:
                self.assertEqual(control._prompt_for_token('GPU Research'), token)
            argv = run.call_args.args[0]
            self.assertEqual(argv[:4], ['zenity', '--entry', '--hide-text', '--title'])
            self.assertNotIn(token, ' '.join(argv))
            notify.assert_not_called()

    def seed_dsh_version(self, home, version):
        manifest = home / '.npm/_npx/fixedhash/node_modules/@deepseek-ai/dsh'
        manifest.mkdir(parents=True, exist_ok=True)
        (manifest / 'package.json').write_text(json.dumps({'name': '@deepseek-ai/dsh', 'version': version}))

    def test_update_stops_refreshes_and_restarts_on_new_version(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            self.seed_dsh_version(home, '0.1.0')
            control = helper('dsh-control')
            self.assertEqual(control.REFRESH_TIMEOUT, 600)

            def refresh(npx):
                self.seed_dsh_version(home, '0.2.0')

            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'active', return_value=True), \
                    patch.object(control, 'run') as run, \
                    patch.object(control, 'start') as start, \
                    patch.object(control, 'refresh', side_effect=refresh), \
                    patch.object(control, 'notify') as notify:
                control.update('/usr/bin/true', home)
            run.assert_called_once_with('systemctl', '--user', 'stop', 'dsh-local.service')
            start.assert_called_once_with('local')
            self.assertIn('0.1.0 to 0.2.0', notify.call_args.args[0])

    def test_update_unchanged_version_reports_current_and_restarts(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            self.seed_dsh_version(home, '0.1.0')
            control = helper('dsh-control')
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'active', return_value=True), \
                    patch.object(control, 'run'), \
                    patch.object(control, 'start') as start, \
                    patch.object(control, 'refresh') as refresh, \
                    patch.object(control, 'notify') as notify:
                control.update('/usr/bin/true', home)
            refresh.assert_called_once_with('/usr/bin/true')
            start.assert_called_once_with('local')
            self.assertIn('already up to date (0.1.0)', notify.call_args.args[0])

    def test_failed_update_restarts_previous_service_and_raises(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            self.seed_dsh_version(home, '0.1.0')
            control = helper('dsh-control')
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'active', return_value=True), \
                    patch.object(control, 'run'), \
                    patch.object(control, 'refresh', side_effect=RuntimeError('fetch failed')), \
                    patch.object(control.subprocess, 'run') as best_effort, \
                    patch.object(control, 'notify'):
                with self.assertRaises(RuntimeError):
                    control.update('/usr/bin/true', home)
            best_effort.assert_called_once_with(['systemctl', '--user', 'start', 'dsh-local.service'], check=False)

    def test_refresh_fetches_the_exact_service_package_spec(self):
        control = helper('dsh-control')
        with patch.object(control.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            control.refresh('/usr/bin/npx')
        command = run.call_args.args[0]
        self.assertEqual(command[:4], ['/usr/bin/npx', '--yes', '@deepseek-ai/dsh', 'web'])
        self.assertNotIn('--offline', command)
        self.assertEqual(run.call_args.kwargs['timeout'], control.REFRESH_TIMEOUT)
        self.assertEqual(run.call_args.kwargs['env']['DSH_TELEMETRY_DISABLED'], '1')
        with patch.object(control.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaises(RuntimeError):
                control.refresh('/usr/bin/npx')

    def test_update_rejects_remote_targets_at_the_entry_point(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            install.apply_plan(install.build_plan(home, configuration(home)))
            control = helper('dsh-control')
            with patch.dict('os.environ', {'HOME': str(home)}), patch.object(control, 'notify'), patch('sys.argv', ['dsh-control', 'research', 'update']):
                with self.assertRaises(RuntimeError):
                    control.main()


class RemoteServiceTests(unittest.TestCase):
    """SVC-002/SVC-003/SVC-004/SEC-005/TEST-003 — remote lifecycle against faked SSH.

    No real network: subprocess.run is patched inside the loaded dsh-control
    module (SEC-005's exec primitive is the only SSH path, so faking it fakes
    everything). Recorded ssh calls decode back to remote argv lists.
    """

    def control(self, home):
        install.apply_plan(install.build_plan(home, configuration(home)))
        return helper('dsh-control')

    def responder(self, script_results, calls):
        """Fake subprocess.run: match the decoded remote script, record everything."""
        def run(command, **kwargs):
            calls.append((list(command), kwargs))
            remote = shlex.split(shlex.split(command[6])[2])
            for pattern, (status, stdout) in script_results.items():
                if pattern in ' '.join(remote):
                    return subprocess.CompletedProcess(command, status, stdout=stdout, stderr='denied-by-policy')
            raise AssertionError('unmatched remote command: ' + ' '.join(remote))
        return run

    def remotes(self, calls):
        """Decoded remote argv lists, in call order."""
        return [shlex.split(shlex.split(command[6])[2]) for command, _ in calls]

    HAPPY = {'command -v npx': (0, '/home/u/.nvm/versions/node/v22/bin/npx\n'),
             'printf %s': (0, '/home/u/bin:/usr/bin'),
             'id -un': (0, 'research-user\n'),
             'show-user': (0, 'Linger=yes\n'),
             'is-active': (1, ''),
             'systemctl --user stop': (0, ''),
             'systemd-run': (0, 'Running as unit: dsh-research.service\n')}

    def test_service_start_builds_exact_systemd_run_after_stop(self):
        """SVC-002/D-009 — probe, PATH, linger, residue stop, then fresh systemd-run."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            service = targets(configuration(home))['research']['service']
            calls = []
            with patch.object(control.subprocess, 'run', side_effect=self.responder(dict(self.HAPPY), calls)):
                control._service_start('GPU Research', 'research-server', service, 'dsh-research.service')
            ssh_calls = [call for call in calls if call[0][:2] == ['ssh', '-o']]
            self.assertTrue(ssh_calls, 'every exec must go through ssh')
            for command, kwargs in calls:
                self.assertEqual(command[:6], ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', 'research-server'])
                self.assertTrue(kwargs['capture_output'] and kwargs['text'] and kwargs['timeout'] == 30)
            remotes = self.remotes(calls)
            self.assertEqual(remotes[0], ['bash', '-lc', 'command -v npx'])
            self.assertEqual(remotes[2], ['id', '-un'])
            self.assertEqual(remotes[3], ['loginctl', 'show-user', 'research-user', '-p', 'Linger'])
            self.assertEqual(remotes[4], ['systemctl', '--user', 'is-active', '--quiet', 'dsh-research.service'])
            # Residue clear runs BEFORE systemd-run, and its result is ignored (D-009).
            stop_at = next(i for i, remote in enumerate(remotes) if remote[:3] == ['systemctl', '--user', 'stop'])
            run_at = next(i for i, remote in enumerate(remotes) if remote[0] == 'systemd-run')
            self.assertLess(stop_at, run_at)
            started = remotes[run_at]
            self.assertEqual(started[:3], ['systemd-run', '--user', '--unit=dsh-research'])
            self.assertIn('--collect', started)
            self.assertIn('--description=DeepSeek Harness (GPU Research)', started)
            self.assertIn('--property=Restart=on-failure', started)
            self.assertIn('--property=RestartSec=5s', started)
            self.assertIn('--property=KillMode=control-group', started)
            self.assertIn('--setenv=PATH=/home/u/bin:/usr/bin', started)
            self.assertIn('--setenv=DSH_TELEMETRY_DISABLED=1', started)
            self.assertIn('--working-directory=/srv/research', started)
            self.assertEqual(started[-10:], ['npx', '--offline', '--yes', '@deepseek-ai/dsh', 'web',
                                             '--host', '127.0.0.1', '--port', '5080', '--no-open'])

    def test_service_start_active_service_is_not_restarted(self):
        """SVC-002 — is-active short-circuit: no stop, no systemd-run."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            service = targets(configuration(home))['research']['service']
            results = dict(self.HAPPY, **{'is-active': (0, '')})
            calls = []
            with patch.object(control.subprocess, 'run', side_effect=self.responder(results, calls)):
                control._service_start('GPU Research', 'research-server', service, 'dsh-research.service')
            remotes = self.remotes(calls)
            self.assertFalse([r for r in remotes if r[0] == 'systemd-run'])
            self.assertFalse([r for r in remotes if r[:3] == ['systemctl', '--user', 'stop']])

    def test_service_start_without_npx_names_the_probe(self):
        """SVC-002 — a missing prerequisite error says what was probed, not stderr."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            service = targets(configuration(home))['research']['service']
            results = dict(self.HAPPY, **{'command -v npx': (1, '')})
            calls = []
            with patch.object(control.subprocess, 'run', side_effect=self.responder(results, calls)):
                with self.assertRaises(RuntimeError) as caught:
                    control._service_start('GPU Research', 'research-server', service, 'dsh-research.service')
            self.assertIn('npx', str(caught.exception))
            self.assertNotIn('denied-by-policy', str(caught.exception))  # SEC-005
            self.assertFalse([r for r in self.remotes(calls) if r[0] == 'systemd-run'])

    def test_service_start_reports_unreachable_host_not_missing_npx(self):
        """SVC-002 — ssh's own exit 255 is a reach failure, never a prerequisite one."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            service = targets(configuration(home))['research']['service']
            # OpenSSH exits 255 for its OWN failures (host down, refused,
            # BatchMode auth failure) with the remote command never running.
            results = dict(self.HAPPY, **{'command -v npx': (255, '')})
            calls = []
            with patch.object(control.subprocess, 'run', side_effect=self.responder(results, calls)):
                with self.assertRaises(RuntimeError) as caught:
                    control._service_start('GPU Research', 'research-server', service, 'dsh-research.service')
            message = str(caught.exception)
            self.assertIn('Cannot reach', message)
            self.assertIn('online', message)
            self.assertIn('research-server', message)
            self.assertNotIn('npx', message)  # never blame a prerequisite for SSH
            # The probe was the only exec; nothing downstream ran.
            self.assertEqual(len(self.remotes(calls)), 1)

    def test_linger_off_tries_enable_then_names_the_manual_command(self):
        """SVC-002 — never sudo; on refusal hand the user the exact remote command."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            service = targets(configuration(home))['research']['service']
            results = dict(self.HAPPY, **{'show-user': (0, 'Linger=no\n'), 'enable-linger': (1, '')})
            calls = []
            with patch.object(control.subprocess, 'run', side_effect=self.responder(results, calls)):
                with self.assertRaises(RuntimeError) as caught:
                    control._service_start('GPU Research', 'research-server', service, 'dsh-research.service')
            message = str(caught.exception)
            self.assertIn('loginctl enable-linger', message)
            self.assertIn('research-server', message)
            self.assertNotIn('sudo', message)
            remotes = self.remotes(calls)
            self.assertIn(['loginctl', 'enable-linger', 'research-user'], remotes)
            # Nothing beyond the attempted enable ran (SVC-002 order).
            self.assertFalse([r for r in remotes if r[0] == 'systemd-run'])
            self.assertFalse([r for r in remotes if r[:3] == ['systemctl', '--user', 'stop']])

    def test_hostile_command_argv_survives_as_quoted_data(self):
        """SEC-005/TEST-003 — a shell-metacharacter argv element is quoted, never interpolated."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            hostile = 'rm -rf / ; echo pwned $(x)'
            service = {'command': ['npx', '--yes', hostile], 'env': {'A B': "c'd"}, 'workdir': '/w;id',
                       'unit': 'dsh-research.service'}
            calls = []
            with patch.object(control.subprocess, 'run', side_effect=self.responder(dict(self.HAPPY), calls)):
                control._service_start('GPU Research', 'research-server', service, 'dsh-research.service')
            started = [r for r in self.remotes(calls) if r[0] == 'systemd-run'][0]
            self.assertIn(hostile, started)
            self.assertIn("--setenv=A B=c'd", started)  # one element with a space and a quote inside
            self.assertIn('--working-directory=/w;id', started)
            # The ssh script arg is `bash -lc <quoted script>`; inside the
            # script the element sits within single quotes, and shlex.split of
            # the script returns the ORIGINAL element (round-trip = data).
            script = shlex.split([c for c, _ in calls if c[:2] == ['ssh', '-o']][-1][6])[2]
            self.assertIn("'" + hostile + "'", script)
            self.assertEqual(shlex.split(script)[-1], hostile)

    def test_ssh_timeout_surfaces_as_actionable_unreachable(self):
        """SEC-005 — a hung exec yields host/label-only text, never raw stderr."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            with patch.object(control.subprocess, 'run', side_effect=subprocess.TimeoutExpired(['ssh'], 30)):
                with self.assertRaises(RuntimeError) as caught:
                    control._ssh('research-server', ['systemctl', '--user', 'is-active', '--quiet', 'x'])
            self.assertIn('research-server', str(caught.exception))
            self.assertIn('Cannot reach', str(caught.exception))

    def test_managed_start_cascades_service_before_tunnel(self):
        """SVC-002/D-010 — one Start brings service up FIRST, then the tunnel."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            order = []
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, '_service_start', side_effect=lambda *a: order.append('service')), \
                    patch.object(control, 'active', side_effect=[False, True]), \
                    patch.object(control, 'listening', return_value=False), \
                    patch.object(control, 'run', side_effect=lambda *a: order.append('tunnel')), \
                    patch.object(control, 'ready', return_value=True):
                control.start('research')
            self.assertEqual(order, ['service', 'tunnel'])

    def test_unmanaged_start_touches_no_service_and_open_is_plain(self):
        """TEST-003 regression — unmanaged remotes behave exactly as before."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, '_service_start') as service_start, \
                    patch.object(control.subprocess, 'run') as ssh, \
                    patch.object(control, 'active', return_value=True), \
                    patch.object(control, 'ready', return_value=True), \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify'), \
                    patch('sys.argv', ['dsh-control', 'development', 'start']):
                control.main()
            service_start.assert_not_called()
            ssh.assert_not_called()  # no _ssh exec happened at all (byte-identical path)
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'start') as start, \
                    patch.object(control, '_journal_token') as journal, \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify'), \
                    patch('sys.argv', ['dsh-control', 'development', 'open']):
                control.main()
            start.assert_called_once_with('development')
            journal.assert_not_called()
            self.assertEqual(popen.call_args.args[0],
                             [str(home / '.local/bin/dsh-webapp'), 'development', 'http://localhost:4081/'])

    def test_managed_open_uses_journal_token_when_found(self):
        """SVC-004/SEC-005 — token found: webapp gets the bare token; token in no message."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            token = 'JournalTOKENfound123'
            journal = ('service starting\n'
                       'dsh web: http://127.0.0.1:5080/?token=OldTOKENrotated000\n'
                       'info line\n'
                       f'dsh web: http://localhost:5080/?token={token}\n')
            results = {'journalctl': (0, journal)}
            calls = []
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'start'), \
                    patch.object(control.subprocess, 'run', side_effect=self.responder(results, calls)), \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify') as notify, \
                    patch('sys.argv', ['dsh-control', 'research', 'open']):
                control.main()
            self.assertEqual(popen.call_args.args[0], [str(home / '.local/bin/dsh-webapp'), 'research', token])
            # LAST matching line wins (fresh process after a restart).
            self.assertEqual(self.remotes(calls)[0][:7],
                             ['journalctl', '--user', '-u', 'dsh-research.service', '-n', '200', '--no-pager'])
            # SEC-005: the token appears in no notification argument.
            for call in notify.call_args_list:
                self.assertNotIn(token, ' '.join(str(arg) for arg in call.args))
                self.assertNotIn(token, ' '.join(str(arg) for arg in call.kwargs.values()))

    def test_managed_open_falls_back_to_plain_url_without_token(self):
        """SVC-004 — no token line (pre-feature service, rotated journal): today's open."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            calls = []
            results = {'journalctl': (0, 'service up, no login line yet\n')}
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'start'), \
                    patch.object(control.subprocess, 'run', side_effect=self.responder(results, calls)), \
                    patch.object(control.subprocess, 'Popen') as popen, \
                    patch.object(control, 'notify'), \
                    patch('sys.argv', ['dsh-control', 'research', 'open']):
                control.main()
            self.assertEqual(popen.call_args.args[0],
                             [str(home / '.local/bin/dsh-webapp'), 'research', 'http://localhost:4082/'])

    def test_stop_service_and_service_logs_require_a_managed_remote(self):
        """SVC-003 — refused for local and unmanaged with the exact message."""
        for target in ('local', 'development'):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as folder:
                home = Path(folder)
                control = self.control(home)
                for action in ('stop-service', 'service-logs'):
                    with patch.dict('os.environ', {'HOME': str(home)}), \
                            patch.object(control, 'notify'), \
                            patch.object(control.subprocess, 'run') as run, \
                            patch.object(control, 'run') as launch, \
                            patch('sys.argv', ['dsh-control', target, action]):
                        with self.assertRaises(RuntimeError) as caught:
                            control.main()
                    self.assertEqual(str(caught.exception), 'This target has no managed DSH service.')
                    run.assert_not_called()
                    launch.assert_not_called()

    def test_stop_service_stops_only_the_transient_unit_and_notifies(self):
        """SVC-003/D-010 — SSH systemctl stop of dsh-<id>.service, tunnel untouched."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            calls = []
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control.subprocess, 'run',
                                 side_effect=self.responder({'systemctl --user stop': (0, '')}, calls)), \
                    patch.object(control, 'notify') as notify, \
                    patch('sys.argv', ['dsh-control', 'research', 'stop-service']):
                control.main()
            self.assertEqual(self.remotes(calls), [['systemctl', '--user', 'stop', 'dsh-research.service']])
            self.assertEqual(notify.call_args.args[0], 'GPU Research DSH service stopped.')

    def test_service_logs_launches_terminal_following_the_journal(self):
        """SVC-003 — terminal running ssh -t journalctl; the remote part is ONE bare arg."""
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            control = self.control(home)
            with patch.dict('os.environ', {'HOME': str(home)}), \
                    patch.object(control, 'run') as launch, \
                    patch.object(control, 'notify'), \
                    patch('sys.argv', ['dsh-control', 'research', 'service-logs']):
                control.main()
            argv = launch.call_args.args
            self.assertEqual(argv[:4], ('omarchy-launch-terminal', 'ssh', '-t', 'research-server'))
            # The journalctl command reaches ssh as a single argument (a
            # second bare arg would be read by ssh as more hosts/options),
            # verbatim: ssh sends it to the remote shell, which tokenizes it
            # there — an outer shell-quote would make the remote bash see one
            # giant command name (live defect 2026-12-06), so the element
            # must equal the bare command text exactly.
            self.assertEqual(len(argv), 5)
            self.assertEqual(argv[4], 'journalctl --user -u dsh-research.service -n 100 --no-pager -f -o cat')


class ShellPluginTest(unittest.TestCase):
    def test_build_plan_includes_shell_plugin_and_makes_bridge_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            settings = install.normalize({'npx': '/usr/bin/npx'}, home)
            plan = install.build_plan(home, settings)
            plugin_dir = home / '.config/omarchy/plugins' / install.PLUGIN_ID
            for rel in install.PLUGIN_FILES:
                self.assertIn(plugin_dir / rel, plan)
            install.apply_plan(plan)
            bridge = plugin_dir / 'dsh_bridge.py'
            self.assertEqual(bridge.stat().st_mode & 0o777, 0o755)

    def test_build_plan_can_skip_plugin_or_menu_independently(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            settings = install.normalize({'npx': '/usr/bin/npx'}, home)
            plugin_dir = home / '.config/omarchy/plugins' / install.PLUGIN_ID
            menu_path = home / '.config/omarchy/extensions/omarchy-menu.jsonc'

            no_plugin = install.build_plan(home, settings, include_plugin=False)
            self.assertIn(menu_path, no_plugin)
            self.assertFalse(any(plugin_dir in p.parents for p in no_plugin))

            no_menu = install.build_plan(home, settings, include_menu=False)
            self.assertNotIn(menu_path, no_menu)
            self.assertIn(plugin_dir / 'Panel.qml', no_menu)

    def test_bridge_reduced_token_enforces_loopback_and_control_char_guards(self):
        spec = importlib.util.spec_from_file_location('dsh_bridge', Path(__file__).resolve().parent / 'plugin/dsh_bridge.py')
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        self.assertEqual(bridge._reduced_token('abc123'), 'abc123')
        self.assertEqual(bridge._reduced_token('http://localhost:3080/?token=abc123'), 'abc123')
        self.assertEqual(bridge._reduced_token('http://127.0.0.1:9999/?token=abc123'), 'abc123')
        self.assertIsNone(bridge._reduced_token('https://localhost:3080/?token=abc123'))
        self.assertIsNone(bridge._reduced_token('http://example.com/?token=abc123'))
        self.assertIsNone(bridge._reduced_token('http://localhost:3080/'))
        self.assertIsNone(bridge._reduced_token('abc\ndef'))


if __name__ == '__main__':
    unittest.main()
