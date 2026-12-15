# Correcciones de autenticación y persistencia — Lumina Academy

**Proyecto:** Lumina Academy
**Módulo:** Firebase Authentication y Realtime Database
**Rama:** `feature/correcciones-firebase`
**Fecha:** 10 de diciembre de 2026

## 1. Objetivo

Corregir inconsistencias detectadas en los procesos de registro, actualización del perfil, cambio de correo electrónico, actualización de contraseñas y eliminación de cuentas de estudiantes.

Las modificaciones dan continuidad a las mejoras de autenticación integradas anteriormente mediante el Pull Request #1.

## 2. Correcciones implementadas

### 2.1. Registro de estudiantes

Se incorporó una comprobación del resultado de `saveUserProfile()` para identificar cuando Firebase Authentication crea una cuenta, pero Realtime Database no consigue guardar el perfil.

En caso de fallo, la aplicación informa que el registro quedó incompleto e intenta cerrar la sesión creada automáticamente.

### 2.2. Actualización del perfil

Se modificó el guardado del perfil desde el dashboard para comprobar la respuesta de Firebase antes de confirmar los cambios.

La aplicación prepara los nuevos datos y solamente actualiza el perfil visible y su copia local después de una respuesta satisfactoria.

### 2.3. Cambio de correo electrónico

Se reemplazó la actualización inmediata del correo por un procedimiento que utiliza `verifyBeforeUpdateEmail()`.

El cambio requiere confirmar un enlace enviado a la nueva dirección. Posteriormente, la aplicación consulta el correo de Firebase Authentication e intenta sincronizarlo con Realtime Database.

### 2.4. Cambio de contraseña

Se eliminó el uso de `.trim()` en los campos de contraseña del perfil para conservar exactamente los caracteres introducidos.

También se mejoró el mensaje relacionado con la autenticación reciente requerida por Firebase.

### 2.5. Eliminación de cuentas

Se modificó el proceso de eliminación para evitar limpiar los datos locales antes de confirmar el resultado.

Se incorporó un mecanismo de respaldo temporal y restauración del perfil cuando falla la eliminación en Authentication.

Este mecanismo no constituye una transacción atómica entre los servicios de Firebase.

### 2.6. Presentación segura de cambios del perfil

Se corrigió la presentación de datos introducidos por el estudiante
en el modal de confirmación del dashboard.

Anteriormente se utilizaba `innerHTML` para mostrar los cambios.
Se sustituyó por la creación de elementos mediante `createElement()`
y la asignación de contenido mediante `textContent`.

Esto evita que los valores introducidos por el usuario sean
interpretados como etiquetas HTML en este componente.

Se realizó una prueba visual introduciendo `<b>Prueba</b>` como
nombre de usuario. El modal mostró los caracteres literalmente,
sin aplicar formato HTML.

## 3. Pruebas realizadas

| ID | Prueba | Resultado |
|---|---|---|
| PC-01 | Fallo simulado al guardar un registro | 3/3 comprobaciones correctas |
| PC-02 | Guardado de perfil exitoso y fallido | 8/8 comprobaciones correctas |
| PC-03 | Verificación y sincronización simulada de correo | 4/4 comprobaciones correctas |
| PC-04 | Cambio de correo con Firebase real | Correcto |
| PC-05 | Coincidencia de correo en Authentication y Realtime Database | Correcto |
| PC-06 | Actualización real de contraseña | Correcto |
| PC-07 | Inicio de sesión con contraseña nueva | Correcto |
| PC-08 | Rechazo de contraseña anterior | Correcto |
| PC-09 | Eliminación simulada y manejo de errores | 5/5 comprobaciones correctas |
| PC-10 | Presentación segura de datos en el modal de confirmación | Correcto |

Las simulaciones utilizaron servicios Firebase sustituidos por implementaciones locales, sin modificar cuentas ni datos reales.

## 4. Control de versiones

| Commit | Descripción |
|---|---|
| `f98e5c7` | Manejo de fallos al guardar perfiles durante el registro |
| `04537ad` | Confirmación de persistencia antes de actualizar el dashboard |
| `9965eaa` | Verificación y sincronización del cambio de correo |
| `eb5692f` | Conservación de contraseñas y mejora de mensajes |
| `a9334f0` | Manejo de errores y restauración durante la eliminación de cuentas |

## 5. Limitaciones pendientes

- La eliminación de cuentas no ha sido probada con Firebase real.
- La restauración del perfil puede fallar ante problemas de conexión o permisos.
- No existe una transacción atómica entre Firebase Authentication y Realtime Database.
- Se requieren pruebas adicionales de sesiones vencidas, desconexiones y reautenticación.
- Las reglas de Realtime Database aún pueden fortalecerse con validaciones de estructura y campos.
- La interfaz todavía conserva algunas referencias a CRYSTAL, cuyo cambio de identidad visual debe coordinarse con el responsable del frontend.

## 6. Conclusión

Las correcciones mejoran el manejo de errores y la consistencia de los datos de autenticación y perfiles de estudiantes.

Las pruebas realizadas muestran resultados satisfactorios en los escenarios evaluados, incluyendo operaciones reales de cambio de correo y contraseña.

Antes de considerar el módulo preparado para producción se requiere completar las pruebas de integración y resolver las limitaciones de seguridad identificadas.