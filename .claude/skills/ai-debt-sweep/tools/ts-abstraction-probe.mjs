#!/usr/bin/env node
// ts-abstraction-probe — B4b needless-abstraction census probe (ts-morph >= 28).
// B4b probe with the C-B4b fixes:
// (1) exported callables of a file reached by `import("<spec>")` are exempt `dynamic-import`;
// (2) no option-never-passed under a flagged param, none for a bag forwarded whole, `Config` dropped from the bag regex;
// (3) TEST_RE covers `test-helpers` files; destructured params render as `fn(#i{a,b})`;
// pass-through carries the `adds-default` / `narrows-arity` exemptions.
// usage: node ts-abstraction-probe.mjs <repoRoot> [--tsconfig tsconfig.json] [--public src/index.ts,...]
// emits JSONL: {id, kind, file, line, name, evidence, exempt?: [reasons]}
// ids: speculative-generality | needless-indirection | unused-knobs | speculative-type-gymnastics
import { Project, SyntaxKind, Node } from 'ts-morph';
import path from 'node:path';
import fs from 'node:fs';

const args = process.argv.slice(2);
const root = path.resolve(args[0] ?? '.');
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const tsconfig = path.join(root, opt('--tsconfig', 'tsconfig.json'));
const project = new Project({ tsConfigFilePath: tsconfig });
const rel = (f) => path.relative(root, f);
const WEAK = args.includes('--weak');

// ---- exemption predicates -------------------------------------------------
const TEST_RE = /(^|\/)(tests?|__tests__|__mocks__|spec|fixtures?|e2e)\/|\.(test|spec|stories)\.[cm]?[jt]sx?$|(^|\/|\.)test-helpers\.[cm]?[jt]s$/;
const FAKE_NAME_RE = /^(Fake|Mock|Stub|Dummy|InMemory|Noop|Test)[A-Z]/;
// Framework hooks: Next/Remix/SvelteKit route modules + conventional handler names.
const FRAMEWORK_FILE_RE = /(^|\/)(app|pages|routes)\/.*(route|page|layout|loader|action|\+server|\+page)\.[cm]?[jt]sx?$|(^|\/)middleware\.[jt]s$/;
const FRAMEWORK_NAME_RE = /^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|loader|action|middleware|generateMetadata|getServerSideProps|getStaticProps|default)$/;
const isTest = (sf) => TEST_RE.test(rel(sf.getFilePath()));

// Public API = everything exported (transitively) from package.json main/exports + --public entries.
function publicEntries() {
  const out = new Set((opt('--public', '') || '').split(',').filter(Boolean).map((p) => path.join(root, p)));
  try {
    const pkg = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
    if (!pkg.private) {
      const add = (v) => { if (typeof v === 'string') out.add(path.join(root, v)); else if (v && typeof v === 'object') Object.values(v).forEach(add); };
      add(pkg.main); add(pkg.module); add(pkg.types); add(pkg.exports);
    }
  } catch { /* no package.json */ }
  return out;
}
const publicSymbols = new Set();
for (const f of publicEntries()) {
  const sf = project.getSourceFile(f.replace(/\.js$/, '.ts')) ?? project.getSourceFile(f);
  if (!sf) continue;
  for (const [, decls] of sf.getExportedDeclarations()) for (const d of decls) publicSymbols.add(d);
}

const GENERATED_RE = /@generated|GENERATED FILE|DO NOT EDIT|auto-?generated/i;
const pkgCache = new Map();
function publicPackage(file) { // nearest package.json is publishable (not private) -> its exports are public API
  let d = path.dirname(file);
  while (d.startsWith(root)) {
    if (pkgCache.has(d)) return pkgCache.get(d);
    const pj = path.join(d, 'package.json');
    if (fs.existsSync(pj)) { let v = false; try { const j = JSON.parse(fs.readFileSync(pj, 'utf8')); v = !j.private && !!(j.exports || j.main || j.module || j.bin); } catch {} pkgCache.set(d, v); return v; }
    d = path.dirname(d);
  }
  return false;
}
function exemptions(node, name) {
  const sf = node.getSourceFile();
  const r = [];
  if (publicSymbols.has(node)) r.push('public-api');
  if (GENERATED_RE.test(sf.getFullText().slice(0, 400))) r.push('generated');
  const owner = Node.isMethodDeclaration(node) ? node.getParent() : node;
  if ((isExportedNode(owner) || (owner !== node && owner.getName?.() && sf.getExportedDeclarations().has(owner.getName()))) && publicPackage(sf.getFilePath())) r.push('public-package');
  if (Node.isExportable?.(node) && node.isDefaultExport?.()) r.push('default-export');
  if (/\.tsx$/.test(sf.getFilePath()) && /^[A-Z]/.test(name)) r.push('component');
  if (FRAMEWORK_FILE_RE.test(rel(sf.getFilePath())) && (FRAMEWORK_NAME_RE.test(name) || isExportedNode(node))) r.push('framework-hook');
  if (Node.isDecorable?.(node) && node.getDecorators?.().length) r.push('decorated');
  if (isTest(sf)) r.push('test-code');
  const dyn = dynImported.get(sf.getFilePath());
  const ownName = (owner.getName?.() ?? name).split('.')[0];
  if (dyn && isExportedNode(owner) && (dyn.has('*') || dyn.has(ownName))) r.push('dynamic-import');
  return r;
}

// Fix 1: findReferences misses `const { f } = await import("./m.js")` (and `m.f` on a namespace binding):
// file -> names read off the dynamic import; '*' when the module object escapes (every export unknowable).
const dynImported = new Map();
const bindingNames = (n) => n.getElements().map((el) => el.getPropertyNameNode()?.getText() ?? el.getNameNode().getText());
function contextualNames(call) { // `() => import("./m.js")` typed `() => Promise<{ f: … }>` reads only `f`
  const ct = call.getContextualType();
  const inner = ct?.getTypeArguments()[0] ?? ct;
  const names = inner && inner.isObject() ? inner.getProperties().map((s) => s.getName()) : [];
  return names.length ? names : ['*'];
}
function dynNames(call) {
  let e = call.getParent();
  let idx = null; // position inside `await Promise.all([import(…), …])`
  if (Node.isArrayLiteralExpression(e) && /^Promise\.all(Settled)?$/.test(e.getParent()?.getExpression?.()?.getText() ?? '')) {
    idx = e.getElements().indexOf(call);
    e = e.getParent().getParent();
  }
  while (e && (Node.isAwaitExpression(e) || Node.isParenthesizedExpression(e))) e = e.getParent();
  if (!e || !Node.isVariableDeclaration(e)) return contextualNames(call);
  let n = e.getNameNode();
  if (idx !== null) {
    const el = Node.isArrayBindingPattern(n) ? n.getElements()[idx] : null;
    if (!el || !Node.isBindingElement(el)) return ['*'];
    n = el.getNameNode();
  }
  if (Node.isObjectBindingPattern(n)) return bindingNames(n);
  if (!Node.isIdentifier(n)) return ['*'];
  const out = [];
  for (const ref of n.findReferencesAsNodes()) {
    if (ref === n) continue;
    const p = ref.getParent();
    if (Node.isPropertyAccessExpression(p) && p.getExpression() === ref) out.push(p.getName());
    else return ['*'];
  }
  return out;
}
for (const sf of project.getSourceFiles()) {
  for (const call of sf.getDescendantsOfKind(SyntaxKind.CallExpression)) {
    if (call.getExpression().getKind() !== SyntaxKind.ImportKeyword) continue;
    const a = call.getArguments()[0];
    if (!a || !(Node.isStringLiteral(a) || Node.isNoSubstitutionTemplateLiteral(a))) continue;
    const spec = a.getLiteralText();
    if (!spec.startsWith('.')) continue;
    const base = path.resolve(path.dirname(sf.getFilePath()), spec);
    const stem = base.replace(/\.[cm]?jsx?$/, '');
    const hit = [base, `${stem}.ts`, `${stem}.tsx`, `${stem}.mts`, `${stem}.cts`, `${base}.ts`, path.join(base, 'index.ts')].map((c) => project.getSourceFile(c)).find(Boolean);
    if (!hit) continue;
    const set = dynImported.get(hit.getFilePath()) ?? new Set();
    for (const nm of dynNames(call)) set.add(nm);
    dynImported.set(hit.getFilePath(), set);
  }
}

// Fix 3 (render): a destructured param prints as `#i{a,b}` / `#i[a,b]`, never its multi-line binding text.
function paramName(p, i) {
  const n = p.getNameNode();
  if (!Node.isObjectBindingPattern(n) && !Node.isArrayBindingPattern(n)) return p.getName();
  const names = n.getElements().filter((e) => Node.isBindingElement(e)).map((e) => e.getPropertyNameNode()?.getText() ?? e.getNameNode().getText());
  return Node.isObjectBindingPattern(n) ? `#${i}{${names.join(',')}}` : `#${i}[${names.join(',')}]`;
}
const forwardedWhole = (fn, name) => fn.getDescendantsOfKind(SyntaxKind.CallExpression).some((call) => call.getArguments().some((a) => Node.isIdentifier(a) && a.getText() === name));
function calleeParamCount(callee) {
  const id = Node.isPropertyAccessExpression(callee) ? callee.getNameNode() : callee;
  const decl = id.getSymbol?.()?.getDeclarations?.()[0];
  const fn = decl && Node.isVariableDeclaration(decl) ? decl.getInitializer() : decl;
  return fn && typeof fn.getParameters === 'function' ? fn.getParameters().length : null;
}
const isExportedNode = (n) => (Node.isExportable(n) && n.isExported()) || (Node.isVariableDeclaration(n) && n.getVariableStatement()?.isExported());

// ---- reference helpers ----------------------------------------------------
function refsOf(nameNode) {
  const out = [];
  for (const ref of nameNode.findReferencesAsNodes()) {
    if (ref === nameNode) continue;
    // drop import/export specifiers: they are plumbing, not uses
    const p = ref.getParent();
    if (p && (Node.isImportSpecifier(p) || Node.isExportSpecifier(p) || Node.isImportClause(p))) continue;
    out.push(ref);
  }
  return out;
}
const where = (n) => ({ file: rel(n.getSourceFile().getFilePath()), line: n.getStartLineNumber() });
const emit = (o) => process.stdout.write(JSON.stringify(o) + '\n');

// ---- collect callables ----------------------------------------------------
function callables(sf) {
  const out = [];
  for (const f of sf.getFunctions()) if (f.getName()) out.push({ node: f, nameNode: f.getNameNode(), name: f.getName(), fn: f });
  for (const v of sf.getVariableDeclarations()) {
    const init = v.getInitializer();
    if (init && (Node.isArrowFunction(init) || Node.isFunctionExpression(init))) out.push({ node: v, nameNode: v.getNameNode(), name: v.getName(), fn: init });
  }
  for (const c of sf.getClasses()) for (const m of c.getMethods()) out.push({ node: m, nameNode: m.getNameNode(), name: `${c.getName()}.${m.getName()}`, fn: m, cls: c });
  return out;
}

// body as a single expression, or null
function singleExpr(fn) {
  const body = fn.getBody?.();
  if (!body) return null;
  if (!Node.isBlock(body)) return body;
  const st = body.getStatements();
  if (st.length !== 1) return null;
  if (Node.isReturnStatement(st[0])) return st[0].getExpression() ?? null;
  if (Node.isExpressionStatement(st[0])) return st[0].getExpression();
  return null;
}
const unwrap = (e) => { while (e && (Node.isAwaitExpression(e) || Node.isAsExpression(e) || Node.isParenthesizedExpression(e) || Node.isNonNullExpression(e) || Node.isSatisfiesExpression(e))) e = e.getExpression(); return e; };

function calleeOrigin(callee) {
  const id = Node.isPropertyAccessExpression(callee) ? callee.getNameNode() : callee;
  const decl = id.getSymbol?.()?.getDeclarations?.()[0];
  if (!decl) return 'unknown';
  const f = decl.getSourceFile().getFilePath();
  return f.includes('/node_modules/') || decl.getSourceFile().isDeclarationFile() ? 'external' : 'local';
}
const implementsMember = (m) => {
  const c = m.getParent?.();
  if (!c || !Node.isClassDeclaration(c)) return false;
  if (m.hasOverrideKeyword?.()) return true;
  const names = [...c.getImplements(), ...(c.getExtends() ? [c.getExtends()] : [])];
  return names.some((h) => h.getType().getProperty(m.getName()));
};
function forwardKind(fn) {
  const e0 = singleExpr(fn);
  const e = unwrap(e0);
  if (!e || !Node.isCallExpression(e)) return null;
  const params = fn.getParameters().map((p) => p.getName());
  const argTexts = e.getArguments().map((a) => a.getText());
  const callee = e.getExpression();
  const cast = e0 !== e && Node.isAsExpression(e0) ? 'cast' : null;
  if (Node.isPropertyAccessExpression(callee) && /^this\.\w+$/.test(callee.getExpression().getText()) && argTexts.length === params.length && argTexts.every((a, i) => a === params[i])) return { kind: 'field-forward', field: callee.getExpression().getText(), callee: callee.getText(), cast };
  if (params.length === 0) return null; // zero-arg wrappers (clock/env seams) are not forwarding
  if (argTexts.length === params.length && argTexts.every((a, i) => a === params[i] || a === `...${params[i]}`)) return { kind: 'same-args', callee: callee.getText(), cast };
  if (Node.isPropertyAccessExpression(callee) && params.includes(callee.getExpression().getText()) && argTexts.every((a) => params.includes(a))) return { kind: 'param-method', callee: callee.getText(), cast };
  return null;
}
const stmtCount = (fn) => { const b = fn.getBody?.(); return !b ? 0 : Node.isBlock(b) ? b.getStatements().length : 1; };

// ---- probes -----------------------------------------------------------------
const middleMen = new Map(); // class -> {fwd, total, field}
for (const sf of project.getSourceFiles()) {
  if (sf.isDeclarationFile() || sf.getFilePath().includes('/node_modules/')) continue;
  for (const c of callables(sf)) {
    const refs = refsOf(c.nameNode);
    const prodRefs = refs.filter((r) => !isTest(r.getSourceFile()));
    const ex = exemptions(c.node, c.nameNode.getText());
    const fk = forwardKind(c.fn);
    if (c.cls && !c.fn.isStatic?.() && !implementsMember(c.fn)) {
      const m = middleMen.get(c.cls) ?? { fwd: 0, total: 0, fields: new Set() };
      m.total++; if (fk?.kind === 'field-forward') { m.fwd++; m.fields.add(fk.field); }
      middleMen.set(c.cls, m);
    }
    if (fk && fk.kind !== 'field-forward' && !c.cls) {
      const callExpr = unwrap(singleExpr(c.fn));
      const arity = calleeParamCount(callExpr.getExpression());
      const ptEx = [...ex, ...(c.fn.getParameters().some((p) => p.hasInitializer()) ? ['adds-default'] : []), ...(arity !== null && arity > c.fn.getParameters().length ? ['narrows-arity'] : [])];
      emit({ id: 'needless-indirection', kind: 'pass-through', name: c.name, ...where(c.node), evidence: { forward: fk.kind, callee: fk.callee, calleeOrigin: calleeOrigin(callExpr.getExpression()), cast: fk.cast, fanIn: refs.length }, exempt: ptEx,
        tier: (calleeOrigin(callExpr.getExpression()) === 'local' && /^[A-Za-z_$][\w$]*$/.test(fk.callee)) ? 'strong' : 'weak' });
    } else if (WEAK && prodRefs.length === 1 && refs.length === 1 && stmtCount(c.fn) <= 1 && !c.cls && !isExportedNode(c.node)) {
      emit({ id: 'needless-indirection', kind: 'single-caller-trivial', name: c.name, ...where(c.node), evidence: { fanIn: 1, statements: stmtCount(c.fn), caller: where(refs[0]) }, exempt: ex, tier: 'weak' });
    }
    // unused-knobs: optional / defaulted params and options-object fields
    knobs(c, refs, ex);
  }
}
for (const [cls, m] of middleMen) {
  if (m.total >= 2 && m.fwd === m.total && m.fields.size === 1) {
    const field = [...m.fields][0].replace('this.', '');
    const ctorParam = cls.getConstructors()[0]?.getParameters().find((p) => p.getName() === field);
    if (!ctorParam) continue; // delegating to an owned private field = encapsulation, not a middle man
    emit({ id: 'needless-indirection', kind: 'middle-man-class', name: cls.getName(), ...where(cls), evidence: { methods: m.total, delegate: field, injected: !!ctorParam, delegateType: ctorParam?.getType().getText(cls) }, exempt: [...exemptions(cls, cls.getName()), ...(ctorParam?.getType().isInterface() ? ['adapter-over-port'] : [])] });
  }
}

function knobs(c, refs, ex) {
  const params = c.fn.getParameters();
  const calls = [];
  for (const r of refs) {
    const p = r.getParent();
    const call = Node.isCallExpression(p) && p.getExpression() === r ? p
      : Node.isPropertyAccessExpression(p) && Node.isCallExpression(p.getParent()) && p.getParent().getExpression() === p && p.getNameNode() === r ? p.getParent() : null;
    if (!call) { if (!isTest(r.getSourceFile())) return; else continue; } // escapes as a value (callback/dynamic) -> unknowable
    calls.push(call);
  }
  if (calls.length === 0) return;
  if (calls.some((call) => call.getArguments().some((a) => Node.isSpreadElement(a)))) return; // f(...args) -> unknowable
  params.forEach((p, i) => {
    const optional = p.isOptional() || p.hasInitializer();
    const passed = calls.filter((call) => call.getArguments().length > i);
    if (optional && passed.length === 0 && !p.isRestParameter()) {
      emit({ id: 'unused-knobs', kind: 'param-never-passed', name: `${c.name}(${paramName(p, i)})`, ...where(p), evidence: { callSites: calls.length, default: p.getInitializer()?.getText() ?? 'undefined' }, exempt: ex });
      return; // fix 2: its options would double-report the same knob
    }
    // literal param (boolean/string-literal union) always passed the same literal
    const lits = passed.map((call) => call.getArguments()[i]).map((a) => (Node.isTrueLiteral(a) || Node.isFalseLiteral(a) || Node.isStringLiteral(a) || Node.isNumericLiteral(a)) ? a.getText() : null);
    const prodCalls = calls.filter((call) => !isTest(call.getSourceFile()));
    if (prodCalls.length >= 2 && prodCalls.every((call) => passed.includes(call)) && passed.filter((call) => prodCalls.includes(call)).map((call) => call.getArguments()[i]).every((a) => a.getText() === lits.find(Boolean)) && lits.every((l) => l !== null && l === lits[0])) {
      emit({ id: 'unused-knobs', kind: 'always-same-literal', name: `${c.name}(${paramName(p, i)})`, ...where(p), evidence: { callSites: calls.length, literal: lits[0] }, exempt: ex });
    }
    // options-object: optional properties no call site passes
    const t = p.getType();
    const tn = p.getTypeNode();
    const declaredOpts = tn && (Node.isTypeLiteral(tn) || (Node.isTypeReference(tn) && tn.getTypeArguments().length === 0 && /(Options|Opts|Settings|Props)$/.test(tn.getTypeName().getText())));
    const wholeBag = Node.isIdentifier(p.getNameNode()) && forwardedWhole(c.fn, p.getName()); // fix 2: callers of the target may pass it
    const props = declaredOpts && !wholeBag && t.isObject() && !t.isArray() ? t.getProperties().filter((s) => s.isOptional?.() ?? (s.getFlags() & 16777216)) : [];
    if (!props.length) return;
    const seen = new Set();
    for (const call of calls) {
      const a = call.getArguments()[i];
      if (!a) continue;
      if (!Node.isObjectLiteralExpression(a) || a.getProperties().some((q) => Node.isSpreadAssignment(q))) return; // dynamic -> skip
      for (const q of a.getProperties()) if (q.getName) seen.add(q.getName());
    }
    for (const s of props) if (!seen.has(s.getName())) emit({ id: 'unused-knobs', kind: 'option-never-passed', name: `${c.name}(${paramName(p, i)}.${s.getName()})`, ...where(p), evidence: { callSites: calls.length }, exempt: ex });
  });
}

// speculative-generality: single-implementation interfaces / abstract classes; one-product factories; one-entry registries
for (const sf of project.getSourceFiles()) {
  if (sf.isDeclarationFile() || isTest(sf) || sf.getFilePath().includes('/node_modules/')) continue;
  const abstractions = [...sf.getInterfaces().filter((i) => i.getMethods().length > 0), ...sf.getClasses().filter((c) => c.isAbstract())];
  for (const a of abstractions) {
    const prodImpl = [], testImpl = [];
    let testRefs = 0;
    for (const r of refsOf(a.getNameNode())) {
      const rsf = r.getSourceFile();
      const heritage = r.getFirstAncestorByKind(SyntaxKind.HeritageClause);
      const varDecl = r.getFirstAncestorByKind(SyntaxKind.VariableDeclaration);
      const implName = heritage ? heritage.getParent().getName?.() : varDecl && varDecl.getTypeNode()?.getText() === a.getName() ? varDecl.getName() : null;
      if (isTest(rsf)) testRefs++;
      if (!implName) continue;
      (isTest(rsf) || FAKE_NAME_RE.test(implName) ? testImpl : prodImpl).push(implName);
    }
    if (prodImpl.length <= 1) {
      const ex = exemptions(a, a.getName());
      if (testImpl.length || testRefs) ex.push('port-with-test-fake');
      emit({ id: 'speculative-generality', kind: prodImpl.length ? 'single-impl' : 'zero-impl', name: a.getName(), ...where(a), evidence: { prodImpl, testImpl, testRefs }, exempt: ex });
    }
  }
  for (const c of callables(sf)) {
    if (!/^(create|make|build|new)[A-Z]|Factory|^(create|make|build)$/.test(c.name.split('.').pop()) && !/Factory$/.test(c.cls?.getName() ?? '')) continue;
    const news = c.fn.getDescendantsOfKind(SyntaxKind.NewExpression);
    if (news.some((n) => calleeOrigin(n.getExpression()) !== 'local')) continue; // builtins/externals (Date, URL, Map, SDK clients) are not speculative products
    const products = new Set(news.map((n) => n.getExpression().getText()));
    const hasBranch = c.fn.getDescendantsOfKind(SyntaxKind.IfStatement).length + c.fn.getDescendantsOfKind(SyntaxKind.SwitchStatement).length + c.fn.getDescendantsOfKind(SyntaxKind.ConditionalExpression).length;
    if (products.size === 1 && !hasBranch) emit({ id: 'speculative-generality', kind: 'one-product-factory', name: c.name, ...where(c.node), evidence: { product: [...products][0] }, exempt: exemptions(c.node, c.name) });
  }
  for (const v of sf.getVariableDeclarations()) {
    const init = v.getInitializer();
    const ty = v.getTypeNode()?.getText() ?? '';
    if (init && Node.isObjectLiteralExpression(init) && /^(Record<|Map<|\{ *\[)/.test(ty) && init.getProperties().length === 1 && init.getProperties().every((p) => { const v = p.getInitializer?.(); return v && (Node.isArrowFunction(v) || Node.isFunctionExpression(v) || (Node.isIdentifier(v) && calleeOrigin(v) === 'local')); }))
      emit({ id: 'speculative-generality', kind: 'one-entry-registry', name: v.getName(), ...where(v), evidence: { keys: init.getProperties().map((p) => p.getName?.()) }, exempt: exemptions(v, v.getName()) });
    if (init && Node.isNewExpression(init) && /^Map$/.test(init.getExpression().getText())) {
      const setRefs = refsOf(v.getNameNode()).filter((r) => Node.isPropertyAccessExpression(r.getParent()) && r.getParent().getName() === 'set');
      if (setRefs.some((r) => r.getFirstAncestor((a) => Node.isIterationStatement?.(a) || Node.isForOfStatement(a) || Node.isForInStatement(a) || Node.isForStatement(a) || Node.isWhileStatement(a) || (Node.isCallExpression(a) && /\.(forEach|map)$/.test(a.getExpression().getText()))))) continue;
      const sets = setRefs.length;
      const seed = init.getArguments()[0];
      const seedN = seed && Node.isArrayLiteralExpression(seed) ? seed.getElements().length : 0;
      if (sets + seedN === 1) emit({ id: 'speculative-generality', kind: 'one-entry-registry', name: v.getName(), ...where(v), evidence: { sets, seedN }, exempt: exemptions(v, v.getName()) });
    }
  }
}

// speculative-type-gymnastics: advanced constructs per type alias / signature, with fan-in
const ADV = { ConditionalType: SyntaxKind.ConditionalType, InferType: SyntaxKind.InferType, MappedType: SyntaxKind.MappedType, TemplateLiteralType: SyntaxKind.TemplateLiteralType, IndexedAccessType: SyntaxKind.IndexedAccessType, TypeOperator: SyntaxKind.TypeOperator, TypePredicate: SyntaxKind.TypePredicate };
for (const sf of project.getSourceFiles()) {
  if (sf.isDeclarationFile() || isTest(sf) || sf.getFilePath().includes('/node_modules/')) continue;
  for (const ta of sf.getTypeAliases()) {
    const kinds = {};
    for (const [k, sk] of Object.entries(ADV)) { const n = ta.getDescendantsOfKind(sk).length; if (n) kinds[k] = n; }
    const recursive = ta.getDescendantsOfKind(SyntaxKind.TypeReference).some((r) => r.getTypeName().getText() === ta.getName());
    if (recursive) kinds.Recursive = 1;
    const distinct = Object.keys(kinds).filter((k) => k !== 'IndexedAccessType' && k !== 'TypeOperator').length; // keyof/T[K] alone are ordinary
    if (distinct < 2) continue; // one construct (a plain mapped/recursive/conditional type) is ordinary TS
    const refs = refsOf(ta.getNameNode()).filter((r) => r.getFirstAncestorByKind(SyntaxKind.TypeAliasDeclaration) !== ta);
    if (refs.filter((r) => !isTest(r.getSourceFile())).length > 1) continue; // reused helpers earn their keep
    emit({ id: 'speculative-type-gymnastics', kind: 'advanced-type-alias', name: ta.getName(), ...where(ta), evidence: { kinds, distinct, fanIn: refs.length, prodFanIn: refs.filter((r) => !isTest(r.getSourceFile())).length }, exempt: exemptions(ta, ta.getName()) });
  }
}
