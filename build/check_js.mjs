// Syntax-check every Code node and every {{ }} expression in workflows/*.json.
import fs from 'node:fs';
import path from 'node:path';
const dir = path.join(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Z]:)/, '$1')), '..', 'workflows');
let bad = 0;
for (const f of fs.readdirSync(dir).filter(f => f.endsWith('.json'))) {
  const wf = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
  const names = new Set(wf.nodes.map(n => n.name));
  for (const [a, c] of Object.entries(wf.connections))
    for (const outs of Object.values(c).flat()) for (const e of (outs || []))
      if (!names.has(a) || !names.has(e.node)) { bad++; console.log(f, 'bad edge', a, '->', e.node); }
  const walk = (v, where) => {
    if (typeof v === 'string' && v.startsWith('=')) {
      for (const m of v.matchAll(/\{\{([\s\S]*?)\}\}(?!\})/g)) {
        try { new Function('$', '$json', '$input', `return (${m[1]});`); }
        catch (e) { bad++; console.log(f, where, 'EXPR', e.message, m[1].slice(0, 120)); }
      }
    } else if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) walk(x, where + '.' + k);
  };
  for (const n of wf.nodes) {
    if (n.type === 'n8n-nodes-base.code') {
      try { new Function('$', '$json', '$input', `return (async function(){${n.parameters.jsCode}\n})`); }
      catch (e) { bad++; console.log(f, n.name, 'JS', e.message); }
    } else walk(n.parameters, n.name);
    for (const m of JSON.stringify(n.parameters).matchAll(/\$\('([^']+)'\)/g))
      if (!names.has(m[1])) { bad++; console.log(f, n.name, 'refers to missing node', m[1]); }
  }
}
console.log(bad ? `${bad} problems` : 'all JS + expressions parse; all node refs exist');
process.exit(bad ? 1 : 0);
