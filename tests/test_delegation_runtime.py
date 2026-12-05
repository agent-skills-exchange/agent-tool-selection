"""Controlled synthetic runtime tests, never a real model or service call."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/local-delegate/scripts'
sys.path.insert(0, str(SCRIPTS))
import local_llm_agent as agent
import local_llm_cli as cli
import local_llm_compare as compare
import local_llm_cost as cost


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.registry = self.root / 'registry.json'
        self.registry.write_text(json.dumps({'default': 'sample', 'endpoints': {
            'sample': {'id': 'sample', 'url': 'https://inference.invalid',
                       'defaults': {'bulk': 'bulk', 'judgement': 'general'}}}}))

    def run_cli(self, command):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            result = cli.main(command)
        return result, out.getvalue(), err.getvalue()

    def arguments(self, *args):
        return ['--registry', str(self.registry), *args]

    def test_ask_has_one_request_to_explicit_route(self):
        with patch.object(cli, 'chat', return_value='answer') as chat:
            result, output, _ = self.run_cli(self.arguments('ask', 'question', '--model', 'chosen'))
        self.assertEqual((result, output.strip()), (0, 'answer'))
        self.assertEqual(chat.call_count, 1)
        self.assertEqual(chat.call_args.args[0].id, 'sample')
        self.assertEqual(chat.call_args.args[1:3], ('chosen', 'question'))

    def test_missing_config_does_not_contact_endpoint(self):
        with patch.object(cli, 'chat', side_effect=AssertionError('network')):
            self.assertEqual(self.run_cli(['ask', 'question', '--model', 'chosen'])[0], 2)

    def test_files_are_all_or_nothing_and_count_bytes(self):
        file = self.root/'unicode.txt'
        file.write_text('éé', encoding='utf-8')
        with patch.object(cli, 'chat', side_effect=AssertionError('network')):
            self.assertEqual(self.run_cli(self.arguments('files', str(file), '-q', 'q',
                                 '--model', 'chosen', '--max-bytes', '3'))[0], 2)
            self.assertEqual(self.run_cli(self.arguments('files', str(self.root/'missing'), '-q', 'q', '--model', 'chosen'))[0], 2)
        with patch.object(cli, 'chat', return_value='summary') as send:
            self.assertEqual(self.run_cli(self.arguments('files', str(file), '-q', 'q', '--model', 'chosen'))[0], 0)
        self.assertIn('éé', send.call_args.args[2])

    def test_write_never_overwrites_or_executes(self):
        output = self.root/'draft.txt'
        with patch.object(cli, 'chat', return_value='untrusted draft'):
            self.assertEqual(self.run_cli(self.arguments('write', '--spec', 'a note', '--model', 'chosen', '--output', str(output)))[0], 0)
        self.assertEqual(output.read_text(), 'untrusted draft')
        with patch.object(cli, 'chat', side_effect=AssertionError('network')):
            self.assertEqual(self.run_cli(self.arguments('write', '--spec', 'a note', '--model', 'chosen', '--output', str(output)))[0], 2)
        self.assertEqual(output.read_text(), 'untrusted draft')

    def test_network_failure_has_no_fallback(self):
        with patch.object(cli, 'chat', side_effect=OSError('offline')) as send:
            result, _, error = self.run_cli(self.arguments('ask', 'q', '--model', 'chosen'))
        self.assertEqual(result, 2)
        send.assert_called_once()
        self.assertIn('offline', error)

    def test_route_has_no_implicit_log_or_probe(self):
        with patch.object(cli, 'log_decision', side_effect=AssertionError('write')):
            result, output, _ = self.run_cli(self.arguments('route', 'summarise files'))
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output)['healthy'], None)

    def test_exploratory_review_uses_exported_diff(self):
        diff = self.root/'candidate.diff'
        diff.write_text('synthetic diff')
        with patch.object(cli, 'chat', return_value='findings') as send:
            self.assertEqual(self.run_cli(self.arguments('review', '--diff', str(diff), '--model', 'chosen'))[0], 0)
        self.assertIn('synthetic diff', send.call_args.args[2])

    def test_safe_scoring_does_not_execute_generated_code(self):
        marker = self.root/'must-not-exist'
        malicious = "open(" + repr(str(marker)) + ", 'w').write('bad')\ndef hello(name): return 'Hello, ' + name + '!'"
        self.assertLess(compare._score_write(malicious), 4)
        self.assertLess(compare._score_write("def hello(name): return __import__('os').system('false')"), 4)
        self.assertFalse(marker.exists())
        self.assertEqual(compare._score_write('def hello(name: str) -> str:\n return f"Hello, {name}!"'), 5)

    def test_bulk_requires_floor_judgement_never_ranks_speed(self):
        base = {'task': 'synthetic', 'kind_score': 'bulk', 'error': None, 'model': 'm'}
        rows = [dict(base, endpoint='slow', quality=3.9, wall_s=10), dict(base, endpoint='fast', quality=2, wall_s=1)]
        self.assertIsNone(compare.pick_winners(rows)['synthetic']['winner'])
        rows[0]['quality'] = 4
        self.assertEqual(compare.pick_winners(rows)['synthetic']['winner']['endpoint'], 'slow')
        for row in rows:
            row.update(kind_score='judgement', quality=5)
        self.assertEqual(compare.pick_winners(rows)['synthetic']['winner']['endpoint'], 'slow')

    def test_compare_existing_output_stops_before_requests(self):
        with patch.object(compare, 'health_check', side_effect=AssertionError('network')):
            with self.assertRaises(FileExistsError):
                compare.main(['--registry', str(self.registry), '--endpoints', 'sample', '--out', str(self.root)])

    def test_comparison_mocked_responses_and_failed_endpoint(self):
        output = self.root/'comparison'
        with patch.object(compare, 'health_check', return_value=True), patch.object(compare, 'chat', return_value='synthetic response') as send:
            with contextlib.redirect_stdout(io.StringIO()):
                result = compare.main(['--registry', str(self.registry), '--endpoints', 'sample', '--out', str(output)])
        self.assertEqual(result, 0)
        self.assertEqual(send.call_count, 3)
        self.assertEqual(len(json.loads((output/'compare.json').read_text())['rows']), 3)
        output = self.root/'failed-comparison'
        with patch.object(compare, 'health_check', return_value=False), patch.object(compare, 'chat', side_effect=AssertionError('fallback')):
            with contextlib.redirect_stdout(io.StringIO()):
                result = compare.main(['--registry', str(self.registry), '--endpoints', 'sample', '--out', str(output)])
        report = json.loads((output/'compare.json').read_text())
        self.assertEqual(result, 1)
        self.assertTrue(all(row['error'] for row in report['rows']))

    def test_requested_reporting_with_synthetic_csv(self):
        file = self.root/'usage.csv'
        file.write_text('Total Tokens,Output Tokens,Input (w/o Cache Write),Cost,Model\n100,20,30,$1.00,example\n200,40,60,Free,example\n')
        summary = cost.summarize_csv(file)
        self.assertEqual(summary['total_tokens'], 300)
        self.assertEqual(summary['total_cost_usd'], 1)
        self.assertEqual(summary['unknown_cost_events'], 0)
        routes = self.root/'routes.jsonl'
        routes.write_text('{"path":"local","kind":"write","endpoint_id":"sample"}\n')
        result = cost.attribute(summary, cost.summarize_routes(routes))
        self.assertIsNotNone(result['estimated_avoided_tokens'])
        self.assertIn('Approximate', result['caveat'])

    def test_reporting_rejects_nonfinite_and_surfaces_missing_data(self):
        for value in ('NaN', 'inf', '-1', ''):
            self.assertIsNone(cost._parse_cost(value))
        file = self.root/'partial.csv'
        file.write_text('Cost,Total Tokens\nNaN,not-a-number\n')
        summary = cost.summarize_csv(file)
        self.assertEqual(summary['unknown_cost_events'], 1)
        result = cost.attribute(summary, {'local': 1})
        self.assertTrue(result['incomplete_inputs'])
        self.assertIsNone(result['estimated_avoided_usd'])
        routes = self.root/'invalid.jsonl'
        routes.write_text('not json\n[]\n{"path": []}\n')
        self.assertEqual(cost.summarize_routes(routes)['invalid_entries'], 3)
        with self.assertRaises(FileNotFoundError):
            cost.summarize_routes(self.root/'missing')

    def test_agent_loop_uses_only_injected_host_callbacks(self):
        tools = [{'type': 'function', 'function': {'name': 'read_evidence'}}]
        call = {'id': 'one', 'function': {'name': 'read_evidence', 'arguments': '{"path":"fixture"}'}}
        request = Mock(side_effect=[{'tool_calls': [call]}, {'content': 'answer'}])
        execute = Mock(return_value='synthetic evidence')
        result = agent.run_agent('task', model='qualified', tools=tools, request=request, execute=execute, max_steps=2)
        self.assertTrue(result['complete'])
        execute.assert_called_once_with('read_evidence', {'path': 'fixture'})
        self.assertEqual(request.call_args.kwargs['messages'][-1]['content'], 'synthetic evidence')

    def test_agent_validates_whole_response_before_any_operation(self):
        good = {'id': 'one', 'function': {'name': 'known', 'arguments': '{}'}}
        bad = {'id': 'two', 'function': {'name': 'unknown', 'arguments': '{}'}}
        execute = Mock(side_effect=AssertionError('execution'))
        with self.assertRaises(ValueError):
            agent.run_agent('task', model='m', tools=[{'function': {'name': 'known'}}],
                            request=lambda **kw: {'tool_calls': [good, bad]}, execute=execute, max_steps=1)
        execute.assert_not_called()

    def test_agent_denial_and_step_exhaustion_are_not_success(self):
        tools = [{'function': {'name': 'known'}}]
        request = lambda **kw: {'tool_calls': [{'id': 'one', 'function': {'name': 'known', 'arguments': '{}'}}]}
        with self.assertRaises(PermissionError):
            agent.run_agent('task', model='m', tools=tools, request=request,
                            execute=Mock(side_effect=PermissionError('denied')), max_steps=1)
        result = agent.run_agent('task', model='m', tools=tools, request=request,
                                 execute=lambda *args: 'evidence', max_steps=1)
        self.assertFalse(result['complete'])
