// auth-functions.js — Autenticación Firebase con fallback a modo demo

// ── Helpers ──────────────────────────────────────────────────────────
function _firebaseDisponible() {
  return window._firebaseReady === true &&
    typeof firebase !== 'undefined' &&
    firebase.apps && firebase.apps.length > 0;
}

function getFirebaseErrorMessage(code) {
  const msgs = {
    'auth/email-already-in-use': 'Este correo ya está registrado',
    'auth/invalid-email': 'Correo inválido',
    'auth/weak-password': 'La contraseña es muy débil (mínimo 6 caracteres)',
    'auth/user-not-found': 'Usuario no encontrado',
    'auth/wrong-password': 'Contraseña incorrecta',
    'auth/too-many-requests': 'Demasiados intentos. Intenta más tarde',
    'auth/user-disabled': 'Esta cuenta ha sido desactivada',
    'auth/requires-recent-login': 'Por seguridad, debes iniciar sesión nuevamente antes de realizar este cambio.',
    'auth/operation-not-allowed': 'Operación no permitida',
    'auth/invalid-credential': 'Credenciales inválidas. Verifica tu correo y contraseña',
    'auth/network-request-failed': 'Error de red. Verifica tu conexión a Internet',
  };
  return msgs[code] || 'Error de autenticación. Intenta de nuevo';
}

// ── REGISTRO ──────────────────────────────────────────────────────────
async function registerUser(email, password, userProfile) {
  if (!_firebaseDisponible()) {
    return {
      success: false,
      message: 'El registro de usuarios requiere una conexión activa con Firebase.'
    };
  }

  try {
    const cred = await firebase.auth().createUserWithEmailAndPassword(email, password);
    const user = cred.user;

    const resultadoPerfil = await saveUserProfile(user.uid, {
      email,
      firstName: userProfile.firstName,
      lastName: userProfile.lastName,
      name: `${userProfile.firstName} ${userProfile.lastName}`.trim(),
      university: userProfile.university,
      universityName: userProfile.universityName,
      universityImage: userProfile.universityImage,
      area: userProfile.area || null,
      areaName: userProfile.areaName || null,
      createdAt: new Date().toISOString(),
      updatedAt: new Date().toISOString(),
    });
    if (!resultadoPerfil.success) {
      try {
        await firebase.auth().signOut();
      } catch (errorSalida) {
        console.error('Error al cerrar la sesión incompleta:', errorSalida);
      }

      return {
        success: false,
        userId: user.uid,
        message: 'La cuenta se creó en Firebase Authentication, pero no se pudo guardar el perfil. No intentes registrarte nuevamente con el mismo correo. Solicita asistencia para completar el registro.'
      };
    }

    localStorage.setItem('userId', user.uid);
    return { success: true, userId: user.uid, message: 'Usuario registrado exitosamente' };
  } catch (error) {
    console.error('Registration error:', error);
    return { success: false, error: error.message, message: getFirebaseErrorMessage(error.code) };
  }
}

// ── LOGIN ─────────────────────────────────────────────────────────────
async function loginUser(email, password) {
  if (!_firebaseDisponible()) {
    return {
      success: false,
      message: 'Firebase no está configurado. Utiliza el modo demostración para probar la aplicación.'
    };

  }

  try {
    const cred = await firebase.auth().signInWithEmailAndPassword(email, password);
    const user = cred.user;
    localStorage.setItem('userId', user.uid);
    const userProfile = await getUserProfile(user.uid);
    return { success: true, userId: user.uid, userProfile, message: 'Sesión iniciada exitosamente' };
  } catch (error) {
    console.error('Login error:', error);
    return { success: false, error: error.message, message: getFirebaseErrorMessage(error.code) };
  }
}

// ── MODO DEMOSTRACIÓN LOCAL ──────────────────────────────────
function iniciarSesionDemo() {
  const esLocal = ['localhost', '127.0.0.1']
    .includes(window.location.hostname);

  if (!esLocal || _firebaseDisponible()) {
    return {
      success: false,
      message: 'El modo demostración solo está disponible en el entorno local sin Firebase.'
    };
  }

  const demoUser = {
    uid: 'demo_user',
    name: 'Usuario Demo',
    email: 'demo@local.test',
    university: 'UNAM',
    universityName: 'Universidad Nacional Autónoma de México',
    universityImage: 'UNAM.png'
  };

  sessionStorage.setItem('lumina_demo', '1');
  localStorage.setItem('userId', 'demo_user');
  localStorage.setItem('currentUser', JSON.stringify(demoUser));

  return { success: true };
}

// ── LOGOUT ────────────────────────────────────────────────────────────
async function logoutUser() {
  sessionStorage.removeItem('lumina_demo');
  localStorage.removeItem('userId');
  localStorage.removeItem('currentUser');
  if (!_firebaseDisponible()) {
    return { success: true, message: 'Sesión cerrada' };
  }
  try {
    await firebase.auth().signOut();
    return { success: true, message: 'Sesión cerrada exitosamente' };
  } catch (error) {
    console.error('Logout error:', error);
    return { success: false, error: error.message, message: 'Error al cerrar sesión' };
  }
}

// ── ESTADO AUTH ───────────────────────────────────────────────────────
function getCurrentUser() {
  if (!_firebaseDisponible()) {
    const raw = localStorage.getItem('currentUser');
    return Promise.resolve(raw ? JSON.parse(raw) : null);
  }
  return new Promise(resolve => {
    firebase.auth().onAuthStateChanged(user => resolve(user));
  });
}

async function isUserAuthenticated() {
  if (!_firebaseDisponible()) {
    const esLocal = ['localhost', '127.0.0.1']
      .includes(window.location.hostname);

    return esLocal &&
      sessionStorage.getItem('lumina_demo') === '1' &&
      localStorage.getItem('userId') === 'demo_user';
  }

  const user = await getCurrentUser();
  return user !== null;
}

// ── PERFIL EN BD ──────────────────────────────────────────────────────
async function saveUserProfile(userId, profileData) {
  if (!_firebaseDisponible()) {
    localStorage.setItem('currentUser', JSON.stringify({ ...profileData, uid: userId }));
    return { success: true, message: 'Perfil guardado (local)' };
  }
  try {
    await firebase.database().ref(`users/${userId}`).set(profileData);
    return { success: true, message: 'Perfil guardado exitosamente' };
  } catch (error) {
    console.error('Save profile error:', error);
    return { success: false, error: error.message, message: 'Error al guardar el perfil' };
  }
}

async function getUserProfile(userId) {
  if (!_firebaseDisponible()) {
    try {
      const raw = localStorage.getItem('currentUser');
      return raw ? JSON.parse(raw) : null;
    } catch (_) {
      return null;
    }
  }

  try {
    const snap = await firebase.database()
      .ref(`users/${userId}`)
      .once('value');

    const perfil = snap.val();

    if (!perfil) return null;

    const usuarioAuth = firebase.auth().currentUser;

    // Solo sincronizar el perfil del usuario autenticado.
    if (usuarioAuth && usuarioAuth.uid === userId) {
      try {
        // Consultar el correo actualizado en Authentication.
        await usuarioAuth.reload();

        const correoAuth = firebase.auth().currentUser?.email;

        // Si el correo ya fue cambiado y verificado,
        // sincronizarlo con Realtime Database.
        if (correoAuth && correoAuth !== perfil.email) {
          const resultado = await updateUserProfile(userId, {
            email: correoAuth
          });

          if (resultado.success) {
            perfil.email = correoAuth;
            console.log('Correo sincronizado con Firebase.');
          } else {
            console.warn(
              'No se pudo sincronizar el correo:',
              resultado.message
            );
          }
        }
      } catch (error) {
        console.warn(
          'No se pudo comprobar el correo en Authentication:',
          error
        );
      }
    }

    return perfil;

  } catch (error) {
    console.error('Get profile error:', error);
    return null;
  }
}

async function updateUserProfile(userId, updates) {
  updates.updatedAt = new Date().toISOString();

  if (!_firebaseDisponible()) {
    try {
      const raw = localStorage.getItem('currentUser');
      const user = raw ? JSON.parse(raw) : {};
      const updated = { ...user, ...updates };
      localStorage.setItem('currentUser', JSON.stringify(updated));
      return { success: true, message: 'Perfil actualizado (local)' };
    } catch (_) {
      return { success: false, message: 'Error al actualizar perfil' };
    }
  }
  try {
    await firebase.database().ref(`users/${userId}`).update(updates);
    return { success: true, message: 'Perfil actualizado exitosamente' };
  } catch (error) {
    console.error('Update profile error:', error);
    return { success: false, error: error.message, message: 'Error al actualizar el perfil' };
  }
}

// ── SEGURIDAD ─────────────────────────────────────────────────────────
async function updateUserEmail(newEmail) {
  if (!_firebaseDisponible()) {
    return {
      success: false,
      message: 'Se requiere Firebase para cambiar el correo.'
    };
  }

  try {
    const user = await getCurrentUser();

    if (!user) {
      return {
        success: false,
        message: 'No hay una sesión activa.'
      };
    }

    const correoNuevo = newEmail.trim();

    if (correoNuevo.toLowerCase() ===
      (user.email || '').toLowerCase()) {
      return {
        success: false,
        message: 'El correo nuevo es igual al actual.'
      };
    }

    // Solicitar la verificación antes de cambiar el correo.
    await user.verifyBeforeUpdateEmail(correoNuevo);

    return {
      success: true,
      pendingVerification: true,
      message: 'Enviamos un enlace de verificación al nuevo correo. El cambio se completará cuando lo confirmes.'
    };

  } catch (error) {
    console.error('Update email error:', error);

    if (error.code === 'auth/requires-recent-login') {
      return {
        success: false,
        message: 'Por seguridad, cierra sesión y vuelve a iniciar sesión antes de cambiar el correo.'
      };
    }

    return {
      success: false,
      message: getFirebaseErrorMessage(error.code)
    };
  }
}

async function updateUserPassword(newPassword) {
  if (!_firebaseDisponible()) {
    return { success: false, message: 'Requiere Firebase configurado' };
  }
  try {
    const user = await getCurrentUser();
    if (user) {
      await user.updatePassword(newPassword);
      return { success: true, message: 'Contraseña actualizada exitosamente' };
    }
    return { success: false, message: 'No hay sesión activa' };
  } catch (error) {
    console.error('Update password error:', error);
    return { success: false, error: error.message, message: getFirebaseErrorMessage(error.code) };
  }
}

async function sendPasswordReset(email) {
  if (!_firebaseDisponible()) {
    return { success: false, message: 'Requiere Firebase configurado para enviar correos' };
  }
  try {
    await firebase.auth().sendPasswordResetEmail(email);
    return { success: true, message: 'Correo de recuperación enviado' };
  } catch (error) {
    console.error('Password reset error:', error);
    return { success: false, error: error.message, message: getFirebaseErrorMessage(error.code) };
  }
}

async function deleteUserAccount(userId) {
  if (!_firebaseDisponible()) {
    return {
      success: false,
      message: 'Se requiere Firebase para eliminar la cuenta.'
    };
  }
  let respaldoPerfil = null;
  let perfilEliminado = false;

  try {
    const user = await getCurrentUser();

    if (!user || user.uid !== userId) {
      return {
        success: false,
        message: 'No se pudo verificar la cuenta.'
      };
    }

    const perfilRef = firebase.database().ref(`users/${userId}`);

    // Respaldar temporalmente el perfil antes de eliminarlo.
    const snapshot = await perfilRef.once('value');
    respaldoPerfil = snapshot.val();
    if (respaldoPerfil !== null) {
      await perfilRef.remove();
      perfilEliminado = true;
    }
    try {
      // Intentar eliminar la cuenta de Authentication.
      await user.delete();
    } catch (errorEliminacion) {
      // Si falla, intentar restaurar el perfil.
      if (perfilEliminado) {
        try {
          await perfilRef.set(respaldoPerfil);
        } catch (errorRestauracion) {
          console.error(
            'No se pudo restaurar el perfil:',
            errorRestauracion
          );
          return {
            success: false,
            partialFailure: true,
            message: 'No se pudo completar la eliminación ni restaurar el perfil. Contacta al administrador.'
          };
        }
      }
      throw errorEliminacion;
    }
    // Limpiar la sesión local solo después del éxito.
    localStorage.removeItem('userId');
    localStorage.removeItem('currentUser');
    sessionStorage.removeItem('lumina_demo');
    return {
      success: true,
      message: 'Cuenta eliminada exitosamente.'
    };
  } catch (error) {
    console.error('Delete account error:', error);
    if (error.code === 'auth/requires-recent-login') {
      return {
        success: false,
        message: 'Por seguridad, cierra sesión y vuelve a iniciar sesión antes de eliminar tu cuenta.'
      };
    }
    return {
      success: false,
      message: getFirebaseErrorMessage(error.code)
    };
  }
}
