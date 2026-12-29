"use strict";

// TypeScript resolves lexical bindings in one in-memory source file. No import
// is followed, no project is loaded and no submitted expression is executed.
const ts = require(process.env.GHOST_TRAIL_TYPESCRIPT || "typescript");
const K = ts.SyntaxKind;
const SDK = /^(?:create|get|pollUntilFinished|createTask|getTask|pollTask|listTasks)$/;
const LOCAL_CLIENT = /^(?:\.{1,2}\/|@\/)(?:[\w.-]+\/)*exa(?:[-_]client)?(?:\.[cm]?[jt]s)?$/i;
const AUTHORITY = /^(?:https:\/\/api\.exa\.ai(?::443)?|http:\/\/api\.exa\.ai(?::80)?)(?=\/|$)/i;
const MOCK = /(?:mock|stub|fixture|fake|^test$|^it$|^describe$|^expect$)/i;
const TEST_IMPORT = /(?:^|[/.-])(?:__)?(?:mock|stub|fixture|fake|test)s?(?:__)?(?:$|[/.-])/i;
const TESTING = /(?:^|[/.-])(?:__)?testing(?:__)?(?:$|[/.-])/i;
const URL_TABLE = /^(?:(?:[A-Z0-9]+_)*(?:PROVIDER|SERVICE)_)?(?:API_)?BASE_URLS$/;
const REST_FACTORY = /^(?:create|define|register|build|make)(?:Rest|Http|Api)(?:Pack|Provider|Integration|Connector|Actions)$/;
const VERSIONED_PATH = /^\/research\/v\d+(?:[/?#]|$)/;
const UNSAFE_PATH = /\\|\/(?:\.|%2e){1,2}(?:[\/?#]|$)/i;
const REQUEST = /^(?:fetch|fetchWithRetry|axios|request|rawRequest|requestJson|sendRequest|httpRequest|getJson|postJson|[a-z]*exa(?:Request|Fetch|Client)?|get|post|put|delete|patch)$/i;
const CALLBACK = /^(?:map|then|forEach|invoke|execute|retry|withRetry|callWithRetry)$/;
const PROVIDER = "\0provider:exa";
const TABLE_BASE = "\0table:exa";
const UNKNOWN = "\0";
const NO_ENV = new Map();
const HTTP_VERB = /^(?:post|get|put|delete|patch)$/i;
const RETIREMENT = /\b(?:deprecated|retired|removed)(?! (?:the |extra |old ){0,2}(?:key|token|options?|imports?|parameters?|headers?)\b)/i;
const WARNING = /\b(?:(?:do not|don't|never) (?:use|send|call|run|copy)|no longer (?:available|supported|works)|migrat(?:e|ing|ion)|HTTP 410|no us(?:e|es)|obsoleto)\b/i;
const TARGET_WARNING = /^(?:do not|don't|never) (?:use|send|call|run|copy)(?: (?:(?:this|the) )?(?:Exa )?(?:Research )?(?:request|call|endpoint|method|API|URL|path|route|example|code))?$/i;
const TARGET_RETIREMENT = /^(?:(?:(?:the|this) )?(?:Exa )?(?:Research )?(?:API|request|call|endpoint|method|URL|path|route)(?: is| was| has been)? )?(?:(?:retired|deprecated|removed)(?: (?:API|endpoint|route))?|no longer (?:available|supported|works)|HTTP 410(?: Gone)?|obsoleto)$/i;
const MAX_SOURCE = 256000;

function absent(expr) {
  const n = strip(expr);
  return !n || n.kind === K.NullKeyword || (ts.isIdentifier(n) && n.text === "undefined");
}

function isAccess(n) {
  return n && (ts.isPropertyAccessExpression(n) || ts.isElementAccessExpression(n));
}

function strip(n) {
  while (n && (ts.isAsExpression(n) || ts.isTypeAssertionExpression(n) ||
               ts.isNonNullExpression(n) || ts.isParenthesizedExpression(n) ||
               ts.isAwaitExpression(n) || ts.isSatisfiesExpression(n))) n = n.expression;
  return n;
}

function name(n) {
  n = strip(n);
  if (!n) return "";
  if (ts.isPropertyAccessExpression(n)) return n.name.text;
  if (ts.isElementAccessExpression(n) && ts.isStringLiteralLike(n.argumentExpression))
    return n.argumentExpression.text;
  return ts.isIdentifier(n) || ts.isStringLiteralLike(n) ? n.text : "";
}

function source(text) {
  const file = ts.createSourceFile("input.ts", text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
  const host = {
    getSourceFile: n => n === file.fileName ? file : undefined,
    getDefaultLibFileName: () => "", getCurrentDirectory: () => "",
    fileExists: () => false, readFile: () => undefined,
    useCaseSensitiveFileNames: () => true, getCanonicalFileName: n => n,
    getNewLine: () => "\n", writeFile() {}
  };
  const program = ts.createProgram([file.fileName],
    {noLib: true, noResolve: true, types: [], noEmit: true}, host);
  return [file, program.getTypeChecker()];
}

function scan(text) {
  const [file, checker] = source(text);
  const classes = new Map(), instantiations = new Map();
  const calls = [], roots = new Map(), writes = new Map(), functions = new Map();
  const returns = new Map(), requests = new Map(), types = new Map(), fields = new Map();
  const hits = new Map(), lines = text.split(/\r\n?|\n|\u2028|\u2029/);
  const changed = new Set(), aliases = new Map(), relays = new Set();
  const mutated = new Set(), forwarded = new Map(), reassigned = new Set();
  const callbacks = new Map(), stubs = new Set();
  let fetchChanged = false;
  let budget = 120000;

  function append(map, key, value) {
    if (!key || !value) return;
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(value);
  }

  function symbol(n) {
    n = strip(n);
    if (!n) return;
    if (ts.isIdentifier(n)) {
      if (ts.isShorthandPropertyAssignment(n.parent))
        return checker.getShorthandAssignmentValueSymbol(n.parent);
      return checker.getSymbolAtLocation(n);
    }
    // A field is local to its containing class, including untyped JavaScript.
    if (ts.isPropertyAccessExpression(n) || ts.isElementAccessExpression(n)) {
      if (n.expression.kind === K.ThisKeyword) {
        const cls = ts.findAncestor(n, ts.isClassLike);
        if (cls) return cls.pos + ":" + name(n);
      }
    }
  }

  function member(n) {
    return ts.isClassLike(n.parent) ? n.parent.pos + ":" + name(n.name) : symbol(n.name);
  }

  // A runtime wrapper or polyfill can still perform HTTP requests. Only
  // discard substitutions with visible evidence of a different purpose.
  function nonTransport(expr, depth = 0) {
    const n = strip(expr);
    if (!n || depth > 4) return false;
    if (ts.isBinaryExpression(n) &&
        [K.QuestionQuestionToken, K.BarBarToken].includes(n.operatorToken.kind))
      return (!absent(n.left) && nonTransport(n.left, depth + 1)) || nonTransport(n.right, depth + 1);
    if (ts.isCallExpression(n)) {
      if (name(n.expression) === "require")
        return TEST_IMPORT.test(n.arguments[0]?.text) || TESTING.test(n.arguments[0]?.text);
      return MOCK.test(name(n.expression)) ||
        (name(n.expression) === "fn" && /^(?:jest|vi)$/.test(name(n.expression.expression)));
    }
    return absent(n) || MOCK.test(name(n)) || /^(?:log|logger|warn|debug|print|noop)$/i.test(name(n));
  }

  function assignment(target, value, key = symbol(target)) {
    append(writes, key, strip(value));
    const rhs = strip(value);
    const alias = symbol(isAccess(rhs) && name(rhs) === "defaults" ? rhs.expression : rhs);
    if (key && alias) {
      append(aliases, key, alias);
      append(aliases, alias, key);
    }
    if (key && value && REQUEST.test(name(target)) && !absent(rhs) && nonTransport(rhs)) stubs.add(key);
    if (value && name(target) === "fetch" && !key && nonTransport(value) &&
        (!isAccess(target) || /^(?:globalThis|global|window)$/.test(name(target.expression))))
      fetchChanged = true;
    if (!isAccess(target)) return;
    let obj = target;
    while (isAccess(obj) && --budget > 0) {
      const container = symbol(obj.expression);
      if (container) mutated.add(container);
      if ((obj === target && /^(?:defaults|baseURL|baseUrl)$/.test(name(obj))) ||
          name(obj) === "research") {
        const owner = name(obj.expression) === "defaults" ? obj.expression.expression : obj.expression;
        const root = symbol(owner);
        if (root) changed.add(root);
      }
      obj = obj.expression;
    }
  }

  function visit(n, fn) {
    if (--budget <= 0) return;
    if (ts.isClassDeclaration(n) && n.name) classes.set(symbol(n.name), n);
    if (ts.isNewExpression(n)) append(instantiations, symbol(n.expression), n);
    // Only use an explicit local provider export. An arbitrary dependency
    // named "exa" or a variable named exaProxy is not enough.
    if (ts.isImportDeclaration(n) && !n.importClause?.isTypeOnly &&
        LOCAL_CLIENT.test(n.moduleSpecifier.text) && !TEST_IMPORT.test(n.moduleSpecifier.text)) {
      const imp = n.importClause;
      if (imp?.name && /^(?:exa|exaClient)$/.test(imp.name.text)) roots.set(symbol(imp.name), "client");
      if (imp?.namedBindings && ts.isNamedImports(imp.namedBindings)) {
        for (const spec of imp.namedBindings.elements) {
          if (!spec.isTypeOnly && /^(?:exa|exaClient)$/.test(name(spec.propertyName || spec.name)))
            roots.set(symbol(spec.name), "client");
        }
      }
    }
    if (ts.isImportDeclaration(n) && n.moduleSpecifier.text === "exa-js") {
      const imp = n.importClause;
      if (imp?.name) roots.set(symbol(imp.name), "constructor");
      const named = imp?.namedBindings;
      if (named && ts.isNamedImports(named)) {
        for (const spec of named.elements) {
          if (/^(Exa|default)$/.test(name(spec.propertyName || spec.name)))
            roots.set(symbol(spec.name), "constructor");
        }
      } else if (named) roots.set(symbol(named.name), "module");
    }
    if (ts.isFunctionLike(n) && n.body) {
      fn = n;
      const key = ts.isVariableDeclaration(n.parent) ? symbol(n.parent.name) : member(n);
      if (key) functions.set(key, n);
      if (ts.isArrowFunction(n) && !ts.isBlock(n.body)) append(returns, fn, n.body);
    }
    if (ts.isReturnStatement(n)) append(returns, fn, n.expression);
    if (ts.isVariableDeclaration(n) || ts.isPropertyDeclaration(n) || ts.isParameter(n)) {
      let key = member(n);
      if (ts.isParameter(n) && ts.isConstructorDeclaration(n.parent) && n.modifiers?.length)
        key = n.parent.parent.pos + ":" + name(n.name);
      if (n.type && key) types.set(key, n.type);
      assignment(n.name, n.initializer, key);
      if (n.initializer && ts.isObjectBindingPattern(n.name)) {
        for (const p of n.name.elements)
          fields.set(symbol(p.name), [n.initializer, name(p.propertyName || p.name)]);
      }
    }
    if (ts.isBinaryExpression(n) && ts.isAssignmentOperator(n.operatorToken.kind)) {
      const key = symbol(n.left);
      if (key?.declarations?.some(ts.isParameter)) reassigned.add(key);
      assignment(strip(n.left), n.operatorToken.kind === K.EqualsToken ? n.right : n, key);
    }
    if (ts.isDeleteExpression(n)) assignment(strip(n.expression), undefined);
    if (ts.isCallExpression(n)) {
      calls.push(n);
      if (name(n.expression) === "assign" && name(n.expression.expression) === "Object") {
        const dest = strip(n.arguments[0]);
        const root = symbol(isAccess(dest) && name(dest) === "defaults" ? dest.expression : dest);
        if (root) {
          changed.add(root);
          mutated.add(root);
        }
      }
      if (fn && name(n.expression) === "sendMessage" && n.arguments[0] &&
          ts.isObjectLiteralExpression(n.arguments[0]) &&
          n.arguments[0].properties.length <= 128 &&
          n.arguments[0].properties.some(p => name(p.name) === "type" && p.initializer?.text === "exa") &&
          n.arguments[0].properties.some(p => name(p.name) === "path"))
        relays.add(fn);
      if (REQUEST.test(name(n.expression))) append(requests, fn, n);
      else if (fn && (fetchBinding(strip(n.expression), NO_ENV) ||
          symbol(n.expression)?.declarations?.some(ts.isParameter)))
        append(callbacks, fn, n);
    }
    ts.forEachChild(n, child => visit(child, fn));
  }
  visit(file);
  roots.delete(undefined);
  fields.delete(undefined);
  // Object writes through a local parameter also affect the corresponding
  // argument. Keep these edges directional so independent calls stay separate.
  for (const call of calls) {
    const fn = functions.get(symbol(call.expression));
    if (!fn || fn.parameters.length > 16) continue;
    fn.parameters.forEach((p, i) => append(forwarded, symbol(p.name), symbol(call.arguments[i])));
  }
  // A changed transport invalidates every visible alias, even if the write
  // occurs in a different function. Do not assume an execution order.
  for (const invalid of [changed, mutated]) {
    for (const key of invalid) {
      for (const alias of aliases.get(key) || []) invalid.add(alias);
      if (invalid === mutated) {
        for (const arg of forwarded.get(key) || []) mutated.add(arg);
      }
    }
  }

  function values(key) {
    const assigned = writes.get(key) || [];
    if (assigned.length > 8) return [];
    return assigned.filter(v => !absent(v));
  }

  function sdkMember(receiver, field) {
    if (receiver === "module" && /^(?:Exa|default)$/.test(field)) return "constructor";
    if (receiver === "client" && field === "research") return "research";
    if (receiver === "research" && SDK.test(field)) return "method";
  }

  function factory(op) {
    const key = symbol(op);
    if (changed.has(key)) return;
    const init = single(op, NO_ENV);
    // An optional injected factory is allowed to take its documented
    // default. Do not infer the default when another concrete factory is set.
    if (init && ts.isBinaryExpression(init) &&
        [K.QuestionQuestionToken, K.BarBarToken].includes(init.operatorToken.kind)) {
      const param = symbol(init.left);
      const fallback = strip(init.right);
      if (param?.declarations?.some(d => ts.isParameter(d) && d.questionToken && !d.initializer) &&
          !writes.has(param) && ts.isFunctionLike(fallback)) return fallback;
    }
    const fn = functions.get(key);
    if (fn && (!writes.has(key) || init === fn)) return fn;
  }

  function sdk(expr, depth = 0) {
    if (!expr || ++depth > 15 || --budget < 0) return;
    const n = strip(expr);
    const key = symbol(n);
    if (MOCK.test(name(n)) || changed.has(key)) return;
    if (roots.has(key) && !writes.has(key)) return roots.get(key);
    if (ts.isConditionalExpression(n)) return common([n.whenTrue, n.whenFalse], depth);
    if (ts.isBinaryExpression(n) && [K.QuestionQuestionToken, K.BarBarToken].includes(n.operatorToken.kind))
      return common([n.left, n.right], depth);
    if (ts.isNewExpression(n)) {
      const host = n.arguments?.[1];
      // A runtime setting may select a different destination, but an SDK
      // research method is still present. Reject a known competing host.
      const raw = value(host, NO_ENV);
      if (!absent(host) && raw !== UNKNOWN && !knownOrigin(raw)) return;
      return ["constructor", "module"].includes(sdk(n.expression, depth)) ? "client" : undefined;
    }
    if (ts.isCallExpression(n)) {
      const op = strip(n.expression);
      if ((op.kind === K.ImportKeyword ||
          (ts.isIdentifier(op) && op.text === "require" && !symbol(op))) &&
          n.arguments[0]?.text === "exa-js") return "module";
      if (name(op) === "bind" && sdk(op.expression, depth) === "method") return "method";
      const fn = factory(op);
      if (MOCK.test(name(op))) return;
      if (fn) return common(returns.get(fn), depth);
      if (symbol(op)?.declarations?.some(d =>
        ts.isImportSpecifier(d) && !d.isTypeOnly &&
        /^(?:get|create|make|build)ExaClient$/.test(name(d.propertyName || d.name)) &&
        !TEST_IMPORT.test(d.parent.parent.parent.moduleSpecifier.text))) return "client";
      return;
    }
    if (fields.has(key) && writes.has(key)) return;
    if (fields.has(key)) {
      const [obj, prop] = fields.get(key);
      return sdkMember(sdk(obj, depth), prop);
    }
    if (key && writes.has(key)) return common(values(key), depth);
    const type = types.get(key);
    if (type && ts.isTypeReferenceNode(type) && roots.get(symbol(type.typeName)) === "constructor")
      return "client";
    if (ts.isPropertyAccessExpression(n) || ts.isElementAccessExpression(n))
      return sdkMember(sdk(n.expression, depth), name(n));
  }

  function common(nodes, depth) {
    if (!nodes?.length || nodes.length > 8) return;
    // A guard clause returning null is not evidence of another provider.
    nodes = nodes.filter(n => !absent(n));
    if (!nodes.length) return;
    const tag = sdk(nodes[0], depth);
    if (tag && nodes.slice(1).every(n => sdk(n, depth) === tag)) return tag;
  }

  function single(expr, env) {
    const key = symbol(expr);
    if (!key) return;
    if (env.has(key)) return env.get(key);
    const defs = values(key);
    if (defs.length === 1) return defs[0];
  }

  function resolve(obj, env, invalid) {
    let n = strip(obj);
    for (let i = 0; n && i < 10; i++) {
      const key = symbol(n);
      if (changed.has(key) || invalid?.has(key)) return;
      const def = single(n, env);
      if (!def) return n;
      n = strip(def);
    }
  }

  // Match the exported name, even if the importer renames it. Local names
  // alone cannot identify a transport or a table of service origins.
  function importedName(expr) {
    const key = symbol(expr);
    if (changed.has(key) || mutated.has(key) || writes.has(key) || MOCK.test(name(expr))) return "";
    const spec = key?.declarations?.[0];
    if (!spec || !ts.isImportSpecifier(spec) || spec.isTypeOnly || spec.parent.parent.isTypeOnly) return "";
    const moduleName = spec.parent.parent.parent.moduleSpecifier.text;
    if (TEST_IMPORT.test(moduleName) || TESTING.test(moduleName)) return "";
    const exported = name(spec.propertyName || spec.name);
    return MOCK.test(exported) ? "" : exported;
  }

  function prop(obj, field, env, depth = 0) {
    if (!obj || ++depth > 10 || --budget < 0 || changed.has(symbol(obj))) return;
    obj = strip(obj);
    if (!ts.isObjectLiteralExpression(obj)) return prop(single(obj, env), field, env, depth);
    let result;
    if (obj.properties.length > 128) return;
    for (const p of obj.properties) {
      if (ts.isSpreadAssignment(p) || !p.name || ts.isComputedPropertyName(p.name)) result = undefined;
      else if (name(p.name) === field) result = p.initializer || p.name;
    }
    return result;
  }

  // Resolve static fragments. Keep unknown terms in position to prevent an
  // unresolved authority or leading route from being silently dropped.
  function value(expr, env, depth = 0) {
    if (!expr || ++depth > 15 || --budget < 0) return UNKNOWN;
    const n = strip(expr);
    const read = x => value(x, env, depth);
    let out;
    if (ts.isStringLiteralLike(n)) out = n.text;
    else if (ts.isTemplateExpression(n) && n.templateSpans.length <= 12)
      out = n.head.text + n.templateSpans.map(s => read(s.expression) + s.literal.text).join("");
    else if (ts.isBinaryExpression(n) && n.operatorToken.kind === K.PlusToken)
      out = read(n.left) + read(n.right);
    else if (ts.isCallExpression(n)) {
      const fn = functions.get(symbol(n.expression));
      const results = returns.get(fn);
      if (results?.length === 1 && fn.parameters.length <= 8) {
        const local = new Map(env);
        fn.parameters.forEach((p, i) => {
          const arg = n.arguments[i] || p.initializer;
          if (arg && ts.isIdentifier(p.name)) local.set(symbol(p.name), arg);
        });
        out = value(results[0], local, depth);
      } else if (!fn && /^(?:get|resolve|upstream)?baseurl$/i.test(name(n.expression)) &&
                 n.arguments[0]?.text === "exa") out = PROVIDER;
    } else if (ts.isNewExpression(n) && name(n.expression) === "URL" && n.arguments?.length) {
      const path = read(n.arguments[0]);
      if (/^https?:\/\//.test(path)) out = path;
      else if (n.arguments.length > 1 && !path.includes(UNKNOWN)) {
        try { out = new URL(path, read(n.arguments[1])).href; } catch {}
      }
    } else {
      const def = single(n, env);
      if (def) out = read(def);
      else if (isAccess(n)) {
        const table = name(n) === "exa" && importedName(resolve(n.expression, env, reassigned));
        if (table && URL_TABLE.test(table.replace(/([a-z])([A-Z])/g, "$1_$2").toUpperCase()))
          out = TABLE_BASE;
        else out = read(prop(n.expression, name(n), env));
      }
    }
    return out != null && out.length <= 4096 ? out : UNKNOWN;
  }

  // Track a client forwarded through a constructor into a resource wrapper.
  // Inherited constructors share the same fields. Conflicting builds are ignored.
  const delegated = new Set();
  for (const [field, defs] of writes) {
    if (defs.length !== 1) continue;
    const n = defs[0];
    if (ts.isClassExpression(n)) classes.set(field, n);
  }
  for (const [key, instances] of instantiations) {
    if (!classes.has(key) || instances.length > 16) continue;
    if (!instances.every(n => {
      if (n.arguments?.[0]?.kind !== K.ThisKeyword) return false;
      const parent = ts.findAncestor(n, ts.isClassLike);
      if (!parent) return false;
      return ["baseURL", "baseUrl"].some(label => {
        const defs = values(parent.pos + ":" + label);
        return defs.length === 1 && knownOrigin(value(defs[0], NO_ENV));
      });
    })) continue;
    let cls = classes.get(key);
    for (let i = 0; cls && i < 4; i++) {
      const ctor = cls.members.find(ts.isConstructorDeclaration);
      if (ctor) {
        const arg = symbol(ctor.parameters[0]?.name);
        if (!arg) break;
        delegated.add(arg);
        const forwarded = ctor.body?.statements.some(s =>
          ts.isExpressionStatement(s) && ts.isCallExpression(s.expression) &&
          s.expression.expression.kind === K.SuperKeyword && symbol(s.expression.arguments[0]) === arg);
        if (!forwarded) break;
      }
      cls = classes.get(symbol(cls.heritageClauses?.[0]?.types[0]?.expression));
    }
  }

  function knownOrigin(raw) {
    return AUTHORITY.test(raw) && /^\/?$/.test(raw.replace(AUTHORITY, ""));
  }

  function researchUrl(url) {
    if (url.startsWith(TABLE_BASE)) return VERSIONED_PATH.test(url.slice(TABLE_BASE.length));
    if (url.startsWith(PROVIDER + "/research/")) return true;
    return AUTHORITY.test(url) && /^\/research\/[^/?#\x00]+/.test(url.replace(AUTHORITY, ""));
  }

  function guarded(call, target = false) {
    for (let p = call; p; p = p.parent) {
      if (--budget <= 0) return true;
      if (ts.isCallExpression(p) && MOCK.test(name(p.expression))) return true;
      if (ts.isFunctionLike(p)) {
        const id = p.name || (ts.isVariableDeclaration(p.parent) && p.parent.name);
        if (id && MOCK.test(name(id))) return true;
      }
      if (ts.isIfStatement(p) && p.expression.kind === K.FalseKeyword &&
          call.pos >= p.thenStatement.pos && call.end <= p.thenStatement.end) return true;
    }
    const start = file.getLineAndCharacterOfPosition(call.getStart()).line;
    const prev = lines[start - 1] || "";
    const tail = text.slice(call.end, Math.min(call.end + 160, file.getLineEndOfPosition(call.end)));
    const prefix = text.slice(Math.max(0, call.getStart() - 200), call.getStart());
    const comment = prefix.match(/\/\*[^*]*\*\/\s*$/)?.[0] || "";
    const above = /^\s*(?:\/\/|\/\*|\*)/.test(prev) ? prev.slice(-300) : "";
    if (target) {
      // A note beside the URL may concern other arguments or formatting.
      const after = /^[\s;),]*\/[\/*]/.test(tail) ? tail : "";
      return [above, comment, after].some(note => {
        const message = note.replace(/^[\s;),/*]+|[.!*/\s]+$/g, "");
        return TARGET_RETIREMENT.test(message) || TARGET_WARNING.test(message);
      });
    }
    const note = above + " " + comment + " " + (/^[\s;)]*\/[\/*]/.test(tail) ? tail : "");
    return RETIREMENT.test(note) || WARNING.test(note);
  }

  function record(expr, kind) {
    const line = file.getLineAndCharacterOfPosition(expr.getStart()).line + 1;
    hits.set(line + kind, {line, kind});
  }

  // A transport may be passed directly, or defaulted to the native fetch.
  // Do not infer an HTTP call from an arbitrary callback's spelling.
  function fetchBinding(op, env) {
    if (fetchChanged || !ts.isIdentifier(op) || MOCK.test(op.text)) return false;
    let fn = resolve(op, env, reassigned);
    if (fn && ts.isBinaryExpression(fn) &&
        [K.QuestionQuestionToken, K.BarBarToken].includes(fn.operatorToken.kind)) {
      const input = strip(fn.left);
      if (isAccess(input) && !/^(?:fetch|fetchFn)$/.test(name(input))) return false;
      const source = isAccess(input) ? input.expression : input;
      const key = symbol(source);
      if (writes.has(key) || changed.has(key) || mutated.has(key) ||
          !key?.declarations?.some(ts.isParameter)) return false;
      fn = strip(fn.right);
    }
    return !!fn && ts.isIdentifier(fn) && fn.text === "fetch" && !symbol(fn);
  }

  function actionFields(expr) {
    const obj = resolve(expr, NO_ENV);
    if (!obj || !ts.isObjectLiteralExpression(obj) || obj.properties.length > 128 ||
        mutated.has(symbol(expr)) || guarded(obj)) return;
    const fields = new Map();
    for (const p of obj.properties) {
      if (--budget <= 0 || !p.name || ts.isComputedPropertyName(p.name)) return;
      const key = name(p.name);
      if (!key || fields.has(key)) return;
      const node = p.initializer || p.name;
      // Explicit routing overrides take precedence over provider metadata.
      if (/^(?:host|hostname|port|proxy|transport|base|server)$/i.test(key)) return;
      if (/^(?:baseURL|origin|apiURL)$/i.test(key) && !knownOrigin(value(node, NO_ENV))) return;
      if (/^(?:integrationId|integration|providerId|provider)$/.test(key) &&
          value(node, NO_ENV) !== "exa") return;
      if (/^(?:deprecated|retired|disabled)$/.test(key) && node.kind !== K.FalseKeyword) return;
      if (key === "enabled" && node.kind !== K.TrueKeyword) return;
      if (/^(?:name|description|notice|warning)$/.test(key)) {
        const note = value(node, NO_ENV);
        if (RETIREMENT.test(note) || WARNING.test(note)) return;
      }
      fields.set(key, node);
    }
    return fields;
  }

  // The registration must bind this particular action array to Exa. An
  // isolated definition or an unrelated provider elsewhere is insufficient.
  function registeredActions(call) {
    if (call.arguments.length !== 1 || !REST_FACTORY.test(importedName(call.expression))) return;
    const config = actionFields(call.arguments[0]);
    if (!config || !["integrationId", "integration", "providerId", "provider"].some(k => config.has(k)) ||
        ["url", "path", "endpoint"].some(k => config.has(k))) return;
    const binding = config.get("actions");
    const actions = resolve(binding, NO_ENV);
    if (!actions || !ts.isArrayLiteralExpression(actions) || actions.elements.length > 128 ||
        mutated.has(symbol(binding)) || guarded(actions)) return;
    for (const item of actions.elements) {
      if (--budget <= 0) return;
      const fields = actionFields(item);
      if (!fields || !fields.has("action") || !HTTP_VERB.test(value(fields.get("method"), NO_ENV))) continue;
      const targets = ["url", "path", "endpoint"].map(k => fields.get(k)).filter(Boolean);
      if (targets.length !== 1) continue;
      const url = value(targets[0], NO_ENV);
      if (VERSIONED_PATH.test(url) && !UNSAFE_PATH.test(url) && !guarded(targets[0], true))
        record(targets[0], "http");
    }
  }

  function request(call, env) {
    const op = strip(call.expression);
    if (!call.arguments.length) return;
    const native = fetchBinding(op, env);
    const injected = native && symbol(op);
    if (injected && env.size && reassigned.size)
      env = new Map([...env].filter(([key]) => !reassigned.has(key)));
    const method = native ? "fetch" : name(op);
    if (!REQUEST.test(method)) return;
    const receiver = op.expression, receiverName = name(receiver);
    if (MOCK.test(receiverName) || /^(?:app|router|server|cache|map|dictionary|headers|params)$/i.test(receiverName)) return;
    const local = functions.get(symbol(op));
    if (local && (requests.has(local) || !relays.has(local))) return;
    if (!native && !local && ts.isIdentifier(op)) {
      const key = symbol(op), defs = writes.get(key) || [];
      if (/^(?:fetch|fetchWithRetry|axios)$/.test(method) &&
          (defs.length || key?.declarations?.some(ts.isParameter))) return;
      if (stubs.has(key)) return;
    }
    if (method === "fetch" && fetchChanged) return;
    if (changed.has(symbol(receiver))) return;
    const config = resolve(single(receiver, env), env);
    const constructed = config && ts.isCallExpression(config) && name(config.expression) === "create" &&
      name(config.expression.expression) === "axios";
    if (HTTP_VERB.test(method) && !constructed &&
        !/(?:client|http|axios|request|api|exa)/i.test(receiverName)) return;
    const first = call.arguments[0];
    const paths = injected ? [] :
      ["path", "url", "endpoint"].map(key => prop(first, key, env)).filter(Boolean);
    if (paths.length > 1) return;
    const option = paths[0];
    const target = option || first;
    const url = value(target, env);
    if (UNSAFE_PATH.test(url) || guarded(target, true)) return;
    if (researchUrl(url)) return target;
    if (!/^\/research\/v\d+(?:[/?#]|$|\0)/.test(url)) return;
    const options = option ? first : call.arguments[/^(post|put|patch)$/i.test(method) ? 2 : 1];
    if (method === "fetch" || method === "fetchWithRetry") return;
    if (options && !HTTP_VERB.test(value(options, env))) {
      const obj = resolve(options, env);
      if (!obj || !ts.isObjectLiteralExpression(obj) || obj.properties.length > 128) return;
      const override = prop(obj, "baseURL", env) || prop(obj, "baseUrl", env) || prop(obj, "origin", env);
      if (prop(obj, "host", env) || prop(obj, "hostname", env)) return;
      if (override) return knownOrigin(value(override, env)) ? target : undefined;
      if (obj.properties.some(p => ts.isSpreadAssignment(p) || ts.isComputedPropertyName(p.name))) return;
    }
    if (constructed) {
      const base = value(prop(config.arguments[0], "baseURL", env), env);
      return knownOrigin(base) ? target : undefined;
    }
    if (config && delegated.has(symbol(config))) return target;
    if (config) return;
    if (option) {
      if (relays.has(local)) return target;
      const integration = value(prop(first, "integration", env), env);
      if (/^exa(?:-|$)/i.test(integration) || value(prop(first, "provider", env), env) === "exa")
        return target;
    }
    const cls = ts.findAncestor(call, ts.isClassLike);
    if (receiverName === "HttpClientRequest" && name(cls?.name) === "Exa" &&
        symbol(receiver)?.declarations?.some(d =>
          ts.isImportSpecifier(d) && d.parent.parent.parent.moduleSpecifier.text === "effect/unstable/http"))
      return target;
  }

  for (const call of calls) {
    if (budget <= 0) break;
    const op = strip(call.expression), method = name(op);
    if (guarded(call)) continue;
    registeredActions(call);
    if (sdk(op) === "method" || (["call", "apply"].includes(method) && sdk(op.expression) === "method")) {
      record(ts.isPropertyAccessExpression(op) ? op.name : op, "sdk");
      continue;
    }
    if (CALLBACK.test(method) && sdk(call.arguments[0]) === "method") record(call.arguments[0], "sdk");
    const target = request(call, NO_ENV);
    if (target) record(target, "http");
    const fn = functions.get(symbol(op));
    if (!fn || MOCK.test(method) || fn.parameters.length > 16 || call.arguments.length > 16) continue;
    // Potential callbacks, including unrelated loggers, have their own cap.
    const sinks = [requests.get(fn), callbacks.get(fn)].filter(group => group && group.length <= 16).flat();
    if (!sinks.length) continue;
    const env = new Map();
    fn.parameters.forEach((p, i) => {
      if (call.arguments[i] && ts.isIdentifier(p.name)) env.set(symbol(p.name), call.arguments[i]);
    });
    for (const sink of sinks) {
      if (guarded(sink)) continue;
      const resolved = request(sink, env);
      if (resolved) {
        const arg = env.get(symbol(resolved)) || call.arguments.find(a => {
          const url = value(a, env);
          // The validated URL may span several arguments. Its prefix alone
          // need not include the route version or task identifier.
          return researchUrl(url) || url.replace(AUTHORITY, "").startsWith("/research/");
        }) ||
          call.arguments.map(a => prop(a, "endpoint", env) || prop(a, "path", env) ||
            prop(a, "url", env)).find(Boolean);
        if (arg && !guarded(arg, true)) record(arg, "http");
        else if (!arg && env.has(symbol(sink.expression)) && fetchBinding(strip(sink.expression), env))
          record(resolved, "http");
      }
    }
  }
  return Array.from(hits.values()).sort((a, b) => a.line - b.line);
}

function detect(text) {
  if (typeof text !== "string" || text.length > MAX_SOURCE || text.includes("\0") ||
      !/research/i.test(text) || !/exa/i.test(text)) return [];
  try {
    return scan(text);
  } catch (error) {
    if (error instanceof RangeError) return [];
    throw error;
  }
}

module.exports = {detect};
