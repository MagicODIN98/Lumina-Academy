// Ejecutar con node --test frontend/tests/perfil.test.cjs
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

function entorno() {
  const storage = { userId: 'u', currentUser: '{}' };
  const user = { uid: 'u', email: 'ana@example.org', reload: async () => {},
    getIdTokenResult: async () => ({ claims: { sub: 'u', email: user.email } }) };
  const db = { name: 'Ana', email: user.email, university: 'UNAM', area: '2' };
  const ref = {
    once: async () => ({ val: () => ({ ...db }) }),
    update: async patch => Object.assign(db, patch),
  };
  const ctx = vm.createContext({
    document: { addEventListener() {}, getElementById: () => null, querySelectorAll: () => [] },
    window: { _firebaseReady: true, location: {} }, URLSearchParams,
    firebase: { apps: [{}], auth: () => ({ currentUser: user }), database: () => ({ ref: () => ref }) },
    localStorage: { getItem: k => storage[k], setItem: (k,v) => storage[k] = v },
  });
  ctx.window.firebase = ctx.firebase;
  for (const file of ['js/auth-functions.js', 'pages/app.js']) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, '..', file), 'utf8'), ctx);
  }
  ctx.mostrarToast = msg => ctx.msg = msg;
  ctx.cerrarModal = () => {};
  const run = code => vm.runInContext(code, ctx);
  run("perfilPendiente = { nombre: 'Ana Ruiz' }");
  return { ctx, storage, user, ref, db, run };
}

test('rechazo de Firebase conserva vista y caché', async () => {
  const {ctx, ref, storage, run} = entorno();
  ref.update = async () => { throw Error('denegado'); };
  await ctx.guardarPerfil();
  assert.match(ctx.msg, /No se pudo guardar/);
  assert.equal(storage.currentUser, '{}');
  assert.equal(run('perfil.nombre'), 'Usuario');
});

test('edición de nombre conserva área y navegación al examen', async () => {
  const {ctx, db, storage, run} = entorno();
  await ctx.guardarPerfil();
  assert.match(ctx.msg, /correctamente/);
  assert.equal(db.lastName, 'Ruiz');
  assert.equal(JSON.parse(storage.currentUser).area, '2');
  assert.equal(run('perfil.nombre'), 'Ana Ruiz');
  ctx.irAlTest();
  assert.match(ctx.window.location.href, /area=2/);
});

test('universidad y área viajan juntas sin correo', () => {
  const patch = entorno().ctx.cambiosDePerfil({universidad:'IPN',area:'1'});
  assert.equal(patch.university, 'IPN');
  assert.equal(patch.area, '1');
  assert.ok(!('email' in patch));
});

for (const [caso, preparar] of [
  ['perfil incompleto', e => delete e.db.university],
  ['cambio de sesión', e => e.user.uid = 'otro'],
  ['correo distinto al token', e => e.user.getIdTokenResult = async () => ({claims:{sub:'u',email:'otro'}})],
]) {
  test(caso, async () => {
    const e = entorno();
    preparar(e);
    const result = await e.ctx.updateUserProfile('u', {email:e.user.email});
    assert.equal(result.success, false);
    assert.ok(!e.db.updatedAt);
  });
}

test('correo confirmado se sincroniza sin tocar el nombre', async () => {
  const {ctx, db, user} = entorno();
  db.email = 'anterior@example.org';
  assert.ok((await ctx.updateUserProfile('u', {email:user.email})).success);
  assert.equal(db.email, user.email);
  assert.equal(db.name, 'Ana');
});

test('fallo al releer después de guardar pide recarga', async () => {
  const {ctx, ref, storage} = entorno();
  ref.update = async () => { ref.once = async () => { throw Error(); }; };
  await ctx.guardarPerfil();
  assert.match(ctx.msg, /Recarga/);
  assert.equal(storage.currentUser, '{}');
});
