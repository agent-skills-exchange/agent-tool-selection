"""Synthetic offline runtime tests; no host configuration or live endpoint."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/local-delegate/scripts'
sys.path.insert(0, str(SCRIPTS))
import local_llm_endpoints as endpoints
import local_llm_route as route


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.registry = {'default': 'sample', 'endpoints': {
            'sample': {'id': 'sample', 'url': 'https://inference.invalid/',
                       'defaults': {'bulk': 'bulk-qualified', 'judgement': 'general-qualified'}}}}
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'registry.json'
        self.path.write_text(json.dumps(self.registry))
        self.env_patch = patch.dict(os.environ, {}, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def test_import_needs_no_registry_or_network(self):
        code = ('import sys; sys.path.insert(0, ' + repr(str(SCRIPTS)) + '); '
                'import urllib.request; '
                'urllib.request.urlopen=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("network")); '
                'import local_llm_endpoints, local_llm_route')
        result = subprocess.run([sys.executable, '-I', '-B', '-c', code], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_registry_selection_and_unknown_rejection(self):
        self.assertEqual(endpoints.get_endpoint(reg=self.registry).id, 'sample')
        self.assertEqual(endpoints.resolve_base(reg=self.registry), 'https://inference.invalid')
        with self.assertRaises(KeyError):
            endpoints.get_endpoint('unknown', reg=self.registry)
        empty = dict(self.registry, default='')
        with self.assertRaises(KeyError):
            endpoints.get_endpoint(reg=empty)

    def test_explicit_and_environment_selection(self):
        os.environ['LOCAL_LLM_ENDPOINT'] = 'wrong'
        self.assertEqual(endpoints.get_endpoint('sample', reg=self.registry).id, 'sample')
        self.assertEqual(endpoints.get_endpoint(reg=self.registry).id, 'sample')
        with self.assertRaises(ValueError):
            endpoints.get_endpoint()

    def test_ambient_legacy_override_is_not_read(self):
        os.environ['LLAMA_SWAP_URL'] = 'https://override.invalid/'
        self.assertEqual(endpoints.resolve_base(reg=self.registry), 'https://inference.invalid')
        os.environ['LOCAL_LLM_PREFER_URL'] = '1'
        self.assertEqual(endpoints.resolve_base(reg=self.registry), 'https://inference.invalid')
        self.assertEqual(endpoints.resolve_base('sample', reg=self.registry), 'https://inference.invalid')

    def test_roles_map_without_health_observation(self):
        with patch.object(route, 'health_check', side_effect=AssertionError('unexpected probe')):
            bulk = route.classify('summarise files', registry=self.registry)
            general = route.classify('what is a compiler', registry=self.registry)
        self.assertEqual((bulk.path, bulk.model, bulk.healthy), ('local', 'bulk-qualified', None))
        self.assertEqual(general.model, 'general-qualified')

    def test_sensitive_routes_keep_reviewer_recommendation(self):
        with patch.object(route, 'health_check', side_effect=AssertionError('probe')):
            for kind in ('review', 'security', 'orchestrate'):
                decision = route.classify('task', kind=kind, registry=self.registry)
                self.assertEqual((decision.path, decision.model), ('cloud', None))
            self.assertEqual(route.classify('unclassified task', registry=self.registry).path, 'ask')

    def test_unhealthy_route_asks_without_fallback(self):
        with patch.object(route, 'health_check', return_value=False) as health:
            result = route.classify('summarise files', check_health=True, registry=self.registry)
        health.assert_called_once()
        self.assertEqual((result.path, result.model, result.healthy), ('ask', None, False))

    def test_endpoint_listing_has_no_implicit_probes(self):
        with patch.object(endpoints, 'health_check', side_effect=AssertionError('probe')):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                endpoints.cmd_endpoints_print(reg=self.registry)
        self.assertIn('sample', out.getvalue())

    def test_chat_request_payload_with_mock_transport(self):
        response = io.BytesIO(b'{"choices":[{"message":{"content":" result "}}]}')
        with patch.object(endpoints.urllib.request, 'urlopen', return_value=response) as send:
            answer = endpoints.chat(endpoints.get_endpoint(reg=self.registry), 'bulk-qualified', 'synthetic input', timeout=2)
        request = send.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, 'https://inference.invalid/v1/chat/completions')
        self.assertEqual(payload['model'], 'bulk-qualified')
        self.assertEqual(payload['messages'][0]['content'], 'synthetic input')
        self.assertEqual(send.call_args.kwargs['timeout'], 2)
        self.assertEqual(answer, 'result')

    def test_model_listing_and_failures(self):
        response = io.BytesIO(b'{"data":[{"id":"one"},{"id":"two"}]}')
        with patch.object(endpoints.urllib.request, 'urlopen', return_value=response):
            self.assertEqual(endpoints.list_models(endpoints.get_endpoint(reg=self.registry)), ['one', 'two'])
        with patch.object(endpoints.urllib.request, 'urlopen', side_effect=OSError('offline')):
            self.assertEqual(endpoints.list_models(endpoints.get_endpoint(reg=self.registry)), [])
            self.assertFalse(endpoints.health_check(endpoints.get_endpoint(reg=self.registry)))

    def test_credential_bearing_and_non_http_urls_rejected(self):
        for url in ('https://user:secret@inference.invalid', 'file:///tmp/example',
                    'https://inference.invalid?token=secret', 'https://inference.invalid/#secret',
                    'https://inference.invalid/\nheader'):
            self.registry['endpoints']['sample']['url'] = url
            with patch.object(endpoints.urllib.request, 'urlopen', side_effect=AssertionError('network')):
                with self.assertRaises(ValueError):
                    endpoints.chat(endpoints.get_endpoint(reg=self.registry), 'model', 'test')

    def test_health_paths_cannot_include_credentials_or_redirect_host(self):
        for path in ('//other.invalid', '/status?token=secret', 'https://other.invalid'):
            self.registry['endpoints']['sample']['health_paths'] = [path]
            with self.assertRaises(ValueError):
                endpoints.health_check(endpoints.get_endpoint(reg=self.registry))

    def test_explicit_log_and_dry_run(self):
        log = Path(self.temp.name) / 'route.jsonl'
        decision = route.classify('summarise files', registry=self.registry)
        self.assertIsNone(route.log_decision(decision, dry_run=True))
        self.assertFalse(log.exists())
        with self.assertRaises(ValueError):
            route.log_decision(decision)
        self.assertEqual(route.log_decision(decision, log_path=log), log)
        self.assertEqual(json.loads(log.read_text())['endpoint_id'], 'sample')
