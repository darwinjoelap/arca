# Identidad y traslado entre casas · candidato local

## Alcance

El nombre de usuario es único en ARCA, incluidas las cuentas regionales, de plataforma, inactivas e históricas. Las altas usan minúsculas y PostgreSQL impide duplicados por espacios externos y diferencias de mayúsculas. La cuenta local sigue autenticándose solo en la casa actual. El acceso regional es independiente y su residencia se vincula por membresía. No hay SSO ni deducción de identidad por nombre.

La cuenta local de un miembro trasladado conserva su identificador, nombre de usuario, hash, cambio de clave pendiente y configuración de seguridad. Cambian la casa operativa y la versión de sesión. Se mantienen la ficha de origen inactiva, los cargos anteriores y las operaciones en sus libros. El regreso crea otra ficha, sin reactivar la anterior. El permiso local depende exclusivamente del nuevo perfil.

No se trasladan directores ni administradores en ejercicio. Las cuentas suspendidas, de plataforma, con pertenencias activas contradictorias o con problemas de residencia se bloquean para revisión. Si la ficha no tiene usuario, continúa sin usuario. No se concede ni retira un acceso al elegir un tipo regional incompatible. Las identidades ya separadas en traslados anteriores requieren revisión individual. Un nombre coincidente nunca justifica fusionarlas.

## Procedimiento regional

1. Detener capturas. Comprobar por usuario, dispositivo y origen, incluido el dominio anterior, que no quedan operaciones pendientes ni con error. Cotejar los acuses con el libro. Si falta algún equipo, detener el proceso. El servidor no puede inspeccionar IndexedDB de otro dispositivo.
2. En **Trasladar miembro entre casas**, seleccionar las casas y la ficha. Revisar identidad, tipo, saldo y obligaciones. La revisión firmada caduca a los 15 minutos. Un cambio de usuario, tipo de origen, versión de sesión o nuevas operaciones registradas por la cuenta en origen exige revisar de nuevo.
3. Seleccionar el nuevo perfil, documentar motivo y destino de los fondos, confirmar la conciliación y reautenticarse. El cierre mantiene el saldo de cierre en el acta y deja una cuenta nueva sin fondos. El traslado de saldo genera exclusivamente la salida y entrada personales vinculadas, sujetas a las reglas de equivalencia existentes.
4. Comprobar la sesión nueva en destino y la revocación en origen. Una cola con otra membresía o una captura antigua ambigua recibe 409 y se conserva. Nunca borrar IndexedDB, reasignar UUID ni reenviar una operación como si perteneciera al destino. Si se descubre una cola tardía, revisar en privado su acuse antes de decidir su regularización.

## Migraciones y reversión

- `core.0015_identidad_traslado` exige PostgreSQL con la intercalación `pg_unicode_fast` (ensayado en 18). Bloquea escrituras en la tabla de usuarios durante la comprobación y construcción del índice único. Si hay colisiones, aborta sin publicar nombres. Resolverlas individualmente con el propietario, también cuando una cuenta esté inactiva.
- `organizaciones.0010_identidad_traslado` se ejecuta después y sustituye la unicidad histórica por una sola ficha activa por usuario y casa. Ninguna migración reescribe saldos, movimientos, credenciales o membresías.
- Antes de publicar, repetir el control en copia reciente. Detener escrituras y drenar réplicas durante el cambio de restricciones. No mezclar versiones del traslado. Si hubo traslados posteriores, no revertir el código ni los índices a ciegas. El índice anterior no admite los regresos. Conciliar identidades, fichas y libros en una copia aislada y conservar cualquier operación posterior.

Diagnóstico privado de colisiones en la copia aislada. El resultado contiene solo identificadores internos y debe permanecer fuera del repositorio.

```sql
SELECT array_agg(id ORDER BY id) AS cuentas
FROM core_usuario
GROUP BY lower(trim(username) COLLATE pg_unicode_fast)
HAVING count(*) > 1;
```
