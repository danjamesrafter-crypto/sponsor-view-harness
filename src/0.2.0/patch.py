"""Sponsor View 0.2.0: site queries in the sponsor payload (counts, ages, types only).
Applies to the 0.1.1 index.html. Usage: python3 patch.py index.html"""
import sys
p = sys.argv[1]
s = open(p).read()

def rep(old, new, count=1):
    global s
    n = s.count(old)
    assert n == count, (n, old[:90])
    s = s.replace(old, new)

rep("const VERSION = '0.1.1';", "const VERSION = '0.2.0';")

# 1. policy field: no longer planned
rep("{ id: 'queries', label: 'Open Site Queries', path: 'queries (planned)', cls: 'ops', levels: ['hidden', 'aggregate'], why: 'Count and age by site. Query text stays with the CRO.' }",
    "{ id: 'queries', label: 'Open Site Queries', path: 'info.fw_queries (site queries)', cls: 'ops', levels: ['hidden', 'aggregate'], why: 'Count, age and type by site. Query text, names and reader queries stay with the CRO.' }")

# 2. read the shared query record in loadStudy
rep("  DB.queries = [];\n  SITES.length = 0;",
    "  DB.queries = siteQueries(subs, sess, raw);\n  LIVE.mapping.queries = DB.queries.length;\n  SITES.length = 0;")

helper = r"""
/* ---- Site queries (0.2.0). Read from the record Subject View 0.19, Reader Shell 0.11 and Task Admin share:
   info.fw_queries on the queried subject, session or acquisition, plus the subject's info.fw_query_index.
   Reader queries (from 'reader', or reader_queries on tasks) are never read, so a read result cannot reach the sponsor.
   Only id, site, status, type and dates are kept. Text, people and anchors stay in Flywheel. */
const SITE_QUERY_TARGET_DAYS = 14;
const toMs = v => v == null ? null : typeof v === 'number' ? v : Date.parse(v) || null;
const qType = t => { const x = String(t || 'Other').trim(); return x.charAt(0).toUpperCase() + x.slice(1).toLowerCase(); };
function siteQueries(subs, sess, raw) {
  const out = {}, reader = new Set(), siteOfSub = {}, siteOfSes = {};
  raw.forEach(r => { siteOfSes[r._id] = r.info.site_id; if (!siteOfSub[r.parents.subject]) siteOfSub[r.parents.subject] = r.info.site_id; });
  const add = (q, site, session, full) => {
    if (!q || !q.id) return;
    if (q.from === 'reader') { reader.add(q.id); return; }
    const prev = out[q.id];
    if (prev && prev.full && !full) return;
    out[q.id] = { id: q.id, site: site || 'Unknown', session: session || null, status: q.status === 'closed' ? 'closed' : q.status === 'answered' ? 'answered' : 'open', type: qType(q.type), opened: toMs(q.at), closed: toMs(q.closed_at), full };
  };
  subs.forEach(sub => { const info = sub.info || {}, site = siteOfSub[sub._id];
    (info.fw_query_index || []).forEach(x => add(x, site, x.home && x.home.type === 'session' ? x.home.id : (x.anchor && x.anchor.zid) || null, false));
    (Array.isArray(info.fw_queries) ? info.fw_queries : []).forEach(q => add(q, site, null, true)); });
  sess.forEach(se => { const info = se.info || {}; (Array.isArray(info.fw_queries) ? info.fw_queries : []).forEach(q => add(q, siteOfSes[se._id], se._id, true)); });
  /* the index has no 'from', so a reader query seen in its full record is dropped even if the index listed it */
  return Object.values(out).filter(q => !reader.has(q.id)).map(({ full, ...q }) => q);
}
"""
rep("async function loadStudy() {", helper + "async function loadStudy() {")

# 3. release: per-site query stats and a study summary
rep("    if (shared('queries', policy)) row.queries = db.queries.filter(q => q.status === 'open' && q.site === site.id).length;",
    """    if (shared('queries', policy)) {
      const qs = db.queries.filter(q => q.site === site.id), open = qs.filter(q => q.status !== 'closed'), target = policy.query_target || SITE_QUERY_TARGET_DAYS;
      const ages = open.filter(q => q.opened).map(q => (t - q.opened) / DAY), closeDays = qs.filter(q => q.status === 'closed' && q.opened && q.closed).map(q => (q.closed - q.opened) / DAY);
      /* small sites: a count can point to one subject, so it hides with the rates */
      row.queries = small ? null : open.length;
      row.q_oldest = small || !ages.length ? null : Math.floor(Math.max(...ages));
      row.q_close = small || closeDays.length < 3 ? null : r1(median(closeDays));
      row.q_past = small ? null : ages.filter(a => a > target).length;
      row.q_ages = small ? null : [ages.filter(a => a <= 7).length, ages.filter(a => a > 7 && a <= target).length, ages.filter(a => a > target).length];
      row.q_answered = small ? null : open.filter(q => q.status === 'answered').length;
    }""")
rep("""    row.state = overRate > .12 || (row.qc != null && row.qc < 75) ? 'At Risk' : overRate > .05 || (row.qc != null && row.qc < 88) ? 'Watch' : 'On Track';""",
    """    const qPast = row.q_past || 0;
    row.state = overRate > .12 || (row.qc != null && row.qc < 75) || qPast >= 3 ? 'At Risk' : overRate > .05 || (row.qc != null && row.qc < 88) || qPast > 0 ? 'Watch' : 'On Track';
    row.why = [overRate > .05 && `${over.length} overdue`, row.qc != null && row.qc < 88 && `QC first pass ${row.qc}%`, qPast > 0 && `${qPast} ${qPast === 1 ? 'query' : 'queries'} open over ${policy.query_target || SITE_QUERY_TARGET_DAYS} d`].filter(Boolean).join(', ');""")

rep("""  if (shared('queries', policy)) { const n = db.queries.filter(q => q.status === 'open' && policy.sites.includes(q.site)).length; kpis.push({ id: 'queries', label: 'Open Queries', value: `${n}`, unit: '', sub: 'Raised to sites by the CRO', target: 'sites' }); }""",
    """  if (shared('queries', policy)) {
    const target = policy.query_target || SITE_QUERY_TARGET_DAYS, qs = db.queries.filter(q => policy.sites.includes(q.site)), open = qs.filter(q => q.status !== 'closed');
    const ages = open.filter(q => q.opened).map(q => (t - q.opened) / DAY), past = ages.filter(a => a > target).length, oldest = ages.length ? Math.floor(Math.max(...ages)) : 0;
    const closeDays = qs.filter(q => q.status === 'closed' && q.opened && q.closed).map(q => (q.closed - q.opened) / DAY), types = {};
    open.forEach(q => { types[q.type] = (types[q.type] || 0) + 1; });
    P.query_summary = { target, open: open.length, answered: open.filter(q => q.status === 'answered').length, past, oldest, median_close: closeDays.length >= 3 ? r1(median(closeDays)) : null, by_type: Object.entries(types).sort((a, b) => b[1] - a[1]).map(([label, n]) => ({ label, n })) };
    kpis.push({ id: 'queries', label: 'Open Site Queries', value: `${open.length}`, unit: '', sub: open.length ? `${past} past ${target} d · oldest ${oldest} d` : 'None open at any site', status: past ? 'orange' : 'green', target: 'sites' });
  }""")

# 4. Sites page: aging columns, reason under status, queries card
rep("""    ...(has('queries') ? [{ key: 'queries', header: 'Open Queries', align: 'right' }] : []),""",
    """    ...(has('queries') ? [{ key: 'queries', header: 'Open Queries', align: 'right', render: r => r.queries == null ? n(null) : r.queries },
      { key: 'q_oldest', header: 'Oldest Open', align: 'right', render: r => r.queries == null ? n(null) : r.q_oldest == null ? '–' : html`<span style=${{ color: r.q_oldest > R.query_summary.target ? 'var(--sv-orange, #ffb547)' : undefined }}>${r.q_oldest} d</span>` },
      { key: 'q_close', header: 'Median To Close', align: 'right', render: r => r.queries == null ? n(null) : r.q_close == null ? 'Too few' : r.q_close + ' d' }] : []),""")
rep("""    { key: 'state', header: 'Status', noWrap: true, render: r => html`<${SiteState} v=${r.state} />` }]} /></div><//>
  ${R.qc_reasons""",
    """    { key: 'state', header: 'Status', noWrap: true, render: r => html`<div><${SiteState} v=${r.state} />${r.why && html`<${T} variant="p3" color="muted">${r.why}<//>`}</div>` }]} /></div><//>
  ${R.query_summary && html`<div className="sv-section sv-two"><${Card} padded=${false} header=${html`<${T} variant="h4">Open Site Queries By Age<//><${T} variant="p3" color="muted">Target ${R.query_summary.target} days · counts only<//>`}><div className="sv-scroll"><${Table} dense rowKey="id" rows=${R.sites} columns=${[
      { key: 'id', header: 'Site', noWrap: true, render: r => `Site ${r.id}` },
      { key: 'a0', header: '0-7 d', align: 'right', render: r => r.q_ages ? r.q_ages[0] : n(null) },
      { key: 'a1', header: `8-${R.query_summary.target} d`, align: 'right', render: r => r.q_ages ? r.q_ages[1] : n(null) },
      { key: 'a2', header: `Over ${R.query_summary.target} d`, align: 'right', render: r => r.q_ages ? html`<span style=${{ color: r.q_ages[2] ? 'var(--sv-orange, #ffb547)' : undefined }}>${r.q_ages[2]}</span>` : n(null) },
      { key: 'q_answered', header: 'Answered, Not Closed', align: 'right', render: r => r.q_answered == null ? n(null) : r.q_answered }]} /></div><//>
    <${Card} header=${html`<${T} variant="h4">Open Site Queries By Type<//><${T} variant="p3" color="muted">${R.query_summary.open} open${R.query_summary.median_close != null ? ` · median ${R.query_summary.median_close} d to close` : ''}<//>`}>${R.query_summary.by_type.length ? html`<${Bars} rows=${R.query_summary.by_type} />` : html`<${T} variant="p3" color="muted">No open site queries.<//>`}<//></div>`}
  ${R.qc_reasons""")

# 5. Overview: say why a site needs attention
rep("""{ key: 'state', header: 'Status', render: r => html`<${SiteState} v=${r.state} />` }]} /></div><//>
    <${Card} header=${html`<${T} variant="h4">Recent Activity""",
    """{ key: 'state', header: 'Status', render: r => html`<${SiteState} v=${r.state} />` }, { key: 'why', header: 'Why', render: r => html`<${T} variant="p3" color="light">${r.why || '–'}<//>` }]} /></div><//>
    <${Card} header=${html`<${T} variant="h4">Recent Activity""")

open(p, 'w').write(s)
print('patched', p)
