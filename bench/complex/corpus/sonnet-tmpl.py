import re

def render(tpl, vars, lists):
    def go(s, item):
        def sub(m):
            n, body, v = m.groups()
            if n:
                return ''.join(go(body, x) for x in lists.get(n, []))
            if v == '.':
                return item
            return vars.get(v, '')
        return re.sub(r'\{#([^{}]+)\}(.*?)\{/\1\}|\{([^{}#/]+)\}', sub, s, flags=re.S)
    return go(tpl, '')
