import re
def render(tpl,vars,lists):
    p=re.compile(r'\{#(\w+)\}(.*?)\{/\1\}|\{(\w+)\}|\{\.\}',re.S)
    def ev(s,it):
        def f(m):
            if m.group(1) is not None:
                return ''.join(ev(m.group(2),str(x)) for x in (lists.get(m.group(1)) or []))
            if m.group(3) is not None:
                return vars.get(m.group(3)) or ''
            return it or ''
        return p.sub(f,s)
    return ev(tpl,None)
