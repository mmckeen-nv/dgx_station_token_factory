"""Collect offline assets from real HTML elements and literal JavaScript imports."""
from html.parser import HTMLParser
import json
import re

# Tokenize literal strings and ignore comments before interpreting import/fetch syntax.
# Human-readable UI strings frequently contain "from" adjacent to concatenation.
_TOKENS = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?\*/|`(?:\\[\s\S]|[^`\\])*`|"""
    r"""'(?:\\[\s\S]|[^'\\\n])*'|"(?:\\[\s\S]|[^"\\\n])*"|[a-zA-Z_$][a-zA-Z_$\w]*|[^\s]"""
)

def js_references(text):
    refs=[]
    previous=before=None
    pending=None
    for match in _TOKENS.finditer(text):
        token=match.group()
        if token.startswith(('//','/*')):
            continue
        if pending is not None and token in (',',')'):
            refs.append(pending)
        pending=None
        if token[0] in ("'",'"') and len(token)>=2:
            value=token[1:-1].replace('\\/','/')
            if previous in ('import','from'):
                refs.append(value)
            elif previous=='(' and before in ('import','fetch'):
                pending=value
        before,previous=previous,token
    return refs


class DocumentAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]
        self.imports={}
        self.script=None

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        for attr in ('src','href'):
            if attrs.get(attr):
                self.urls.append(attrs[attr])
        if tag=='script':
            self.script=attrs.get('type','').lower()

    def handle_endtag(self,tag):
        if tag=='script':
            self.script=None

    def handle_data(self,text):
        if self.script=='importmap':
            self.imports.update(json.loads(text).get('imports',{}))
        elif self.script in ('','module','text/javascript','application/javascript'):
            self.urls.extend(js_references(text))
