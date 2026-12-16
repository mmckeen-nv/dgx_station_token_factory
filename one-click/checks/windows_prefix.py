"""Exercise Windows local prompt preparation with synthetic data and the real supervisor template."""
from copy import deepcopy
import sys
import unittest
from pathlib import Path

OPT = Path(__file__).resolve().parents[2] / 'runtime/windows/opt'
sys.path.insert(0, str(OPT))
import prefix_edits as prep

def read(cid, content, name='read', args='{}'):
    return [
        dict(role='assistant', tool_calls=[dict(id=cid, function=dict(name=name, arguments=args))]),
        dict(role='tool', tool_call_id=cid, content=content),
    ]


class PrefixTests(unittest.TestCase):
    def test_template_with_run_suffix(self):
        source = (OPT/'fleet_supervisor.py').read_text().replace('__DGX_OPT_ROOT__', '/opt/tokenfactory')
        template = 'You are ' + source.split("return f'''You are ", 1)[1].split("'''", 1)[0]
        template = template.replace("{w['id']}", 'sample').replace("{w['title']}", 'Studio')
        run = '\nCurrent workload run 549. More variable instructions. This is turn 42. Keep all of them.'
        commissioned = template.replace('{cycle}', '8') + run
        stable = prep.stable_commission(commissioned, 'sample')
        self.assertTrue(stable.startswith('You are now running'))
        self.assertTrue(stable.endswith('You are sample, the Studio worker. This is turn 8.' + run))
        self.assertEqual(stable, prep.stable_commission(stable, 'sample'))
        self.assertEqual(commissioned, prep.stable_commission(commissioned, 'different'))
        altered = commissioned.replace('Use available tools now.', 'Pause work.')
        self.assertEqual(altered, prep.stable_commission(altered, 'sample'))

    def test_exact_prior_read_only(self):
        text = 'X'*4096
        for version in [text, [dict(type='text', text=text)]]:
            with self.subTest(parts=isinstance(version, list)):
                body = dict(messages=read('a', version)+read('b', version)+read('c', version))
                saved = deepcopy(body)
                stats = prep.prepare('sample', body)
                self.assertEqual(stats['repeated_reads'], 1)
                self.assertGreater(stats['saved_chars'], 3900)
                self.assertEqual(body['messages'][3]['tool_call_id'], 'b')
                self.assertIn('response a', str(body['messages'][3]['content']))
                saved['messages'][3] = body['messages'][3]
                self.assertEqual(saved, body)
                self.assertEqual(prep.prepare('sample', body)['repeated_reads'], 0)

    def test_keep_errors_non_reads_images_changed_arguments_and_live_batch(self):
        text = 'X'*4096
        image = [dict(type='text', text=text), dict(type='image_url', image_url={})]
        err = read('e', text)
        err[-1]['is_error'] = True
        live = read('x', text)
        extra = read('y', text)
        live[0]['tool_calls'].extend(extra[0]['tool_calls'])
        live.append(extra[-1])
        body = dict(messages=read('a', text)+read('b', text+'x')+read('c', text, args='{"path":"different"}')+
                    err+read('d', image)+read('f', image)+read('g', text, 'exec')+read('h', text, 'exec')+live)
        initial = deepcopy(body)
        prep.prepare('sample', body)
        self.assertEqual(initial, body)

    def test_tools_are_stable_and_keep_schema_and_choice(self):
        schema = dict(type='object', properties=dict(z=dict(type='string'), a=dict(type='integer')))
        tools = [dict(type='function', function=dict(parameters=schema, name=s)) for s in ('write','edit')]
        body = dict(tools=tools, messages=[dict(role='user', content='Keep this request')], tool_choice='required')
        prep.prepare('sample', body)
        self.assertEqual([t['function']['name'] for t in body['tools']], ['edit','write'])
        self.assertEqual(body['messages'][-1]['content'], 'Keep this request')
        self.assertEqual(body['tool_choice'], 'required')
        self.assertEqual(list(body['tools'][0]['function']['parameters']['properties']), ['z','a'])
        once = deepcopy(body)
        prep.prepare('sample', body)
        self.assertEqual(body, once)

if __name__=='__main__':
    unittest.main()
