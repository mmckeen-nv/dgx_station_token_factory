"""Enhance the basic reports that contain saved table records."""
from functools import lru_cache
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def assets():
    v=ROOT/'basic-table-vendor'
    js=(v/'simple-datatables.js').read_text().split('//# sourceMappingURL=')[0]
    css=(v/'style.css').read_text()
    controls=(ROOT/'report_tables.js').read_text()
    return ('<style>'+css+'''\n.analysis-table-reader .datatable-wrapper{color:inherit;min-width:0}
.analysis-table-reader .datatable-input,.analysis-order-filter input{font:inherit;color:inherit;border:1px solid #657785;background:transparent;padding:.5rem .75rem;border-radius:4px}
.analysis-table-reader[data-analysis-tables="orders"] .datatable-top,.analysis-table-reader[data-analysis-tables="orders"] .datatable-bottom{display:none}
.analysis-table-reader th button{color:inherit;background:transparent;font:inherit}.analysis-order-filter{padding:.6rem 1rem}.analysis-order-filter label{display:flex;align-items:center;gap:1rem;flex-wrap:wrap}
.analysis-table-reader .datatable-table>thead>tr>th,.analysis-table-reader .datatable-table>tbody>tr>td{padding:.45rem .65rem}
.analysis-table-reader .datatable-sorter:before,.analysis-table-reader .datatable-sorter:after{opacity:.65}
</style>'''+ '<script>'+js+'</script><script>'+controls+'</script>')


def present(worker,name,source):
    if name!='index.html' or worker not in ('opencode-01','openclaw-02'):
        return source
    if worker=='opencode-01':
        if (len(source)>90_000 or not re.search(r'work[ -]?order',source,re.I)
                or '<table' not in source.lower() or re.search(r'<(?:canvas|svg|form)\b',source,re.I)):
            return source
        mode='orders'
    else:
        # These released Station templates use the selected fixture outside the tab iterator.
        if 'function renderTable(){' in source and 'const rows = rowsOf(curTab).filter(' in source:
            source=re.sub(r'(:\s*)t(==="C(?:40|42)"\s*\?\s*"<th>)',r'\1curTab\2',source)
        if not ('id="tbl"' in source or 'id="casetable"' in source):
            return source
        mode='citations'
    source=re.sub(r'<body\b',f'<body data-analysis-tables="{mode}"',source,count=1,flags=re.I)
    return re.sub(r'</body\s*>',lambda m:assets()+m.group(),source,count=1,flags=re.I)
