"""Gradio reader for the swarm's saved retrieval experiments."""
import os
import logging
import gradio as gr
from retrieval_data import compare, resolve, study

COLS=['Question','Tenant','As of','Baseline citation','Challenger citation','Baseline document','Challenger document']


def open_report(request: gr.Request):
    entry = request.query_params.get('entry','')
    try:
        bundle = resolve(entry)
        task, rows, checks = study(bundle)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        logging.warning('Retrieval snapshot unavailable: %s', type(exc).__name__)
        from retrieval_data import ID
        path='/api/preview/'+entry if ID.fullmatch(entry) else '/work?agent=hermes-10'
        return None, 'These measurements are unavailable. [Open the saved report]('+path+').', gr.update(choices=['All'],value='All'), '', [], gr.update(visible=False),gr.update(choices=[],value=None),[]
    meta=f'{task} · [Open the original worker report](/api/lab-view/{bundle}/index.html)'
    summary, table=compare(rows,'Held out','All','All outcomes','')
    revisions=[str(v) for v in sorted(checks,reverse=True)]
    return (bundle, meta, gr.update(choices=['All',*sorted({r[1] for r in rows})],value='All'),summary,table,
            gr.update(visible=bool(revisions)),gr.update(choices=revisions,value=revisions[0] if revisions else None),
            checks[int(revisions[0])] if revisions else [])


def filter_queries(bundle, split, tenant, outcome, text):
    return compare(study(bundle)[1],split,tenant,outcome,text or '') if bundle else ('',[])


def show_checks(bundle, revision):
    return study(bundle)[2].get(int(revision),[]) if bundle and revision else []


with gr.Blocks(title='Retrieval Evaluation',analytics_enabled=False) as demo:
    snapshot=gr.State()
    gr.Markdown('# Retrieval Evaluation')
    provenance=gr.Markdown()
    with gr.Tab('Query comparison'):
        gr.Markdown('Compare the recorded citations for the same questions across the baseline and challenger runs.')
        with gr.Row():
            split=gr.Radio(['Held out','Development'],value='Held out',label='Query split')
            tenant=gr.Dropdown(['All'],value='All',label='Tenant')
            outcome=gr.Dropdown(['All outcomes','Changed','Lost citation'],value='All outcomes',label='Citation outcome')
        with gr.Row():
            text=gr.Textbox(label='Find a question or document',max_lines=1,scale=5,placeholder='Search by asset, question or document ID')
            apply=gr.Button('Apply filters',variant='primary',scale=1)
        summary=gr.Markdown()
        table=gr.Dataframe(headers=COLS,datatype='str',interactive=False,label='Paired query results',wrap=True,max_height=540)
    with gr.Tab('Recorded release checks',visible=False) as gate_tab:
        version=gr.Dropdown([],label='Experiment revision')
        gates=gr.Dataframe(headers=['Gate','Status','Check','Evidence'],datatype='str',interactive=False,wrap=True,label='Worker-recorded checks')
    demo.load(open_report,outputs=[snapshot,provenance,tenant,summary,table,gate_tab,version,gates],api_visibility='private')
    gr.on(triggers=[split.input,tenant.input,outcome.input,text.submit,apply.click],fn=filter_queries,
          inputs=[snapshot,split,tenant,outcome,text],outputs=[summary,table],trigger_mode='always_last',api_visibility='private')
    version.input(show_checks,[snapshot,version],gates,api_visibility='private')

if __name__=='__main__':
    demo.launch(server_name='__DGX_LOOPBACK__',server_port=17886,share=False,root_path='/analysis/retrieval',
                max_threads=4,state_session_capacity=256,max_file_size='1kb',enable_monitoring=False,ssr_mode=False,
                footer_links=[],theme=gr.themes.Default(font=['system-ui'],font_mono=['monospace']),
                blocked_paths=[os.environ['ANALYSIS_CATALOG'],os.path.dirname(__file__)])
