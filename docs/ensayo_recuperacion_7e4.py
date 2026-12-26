"""Ensayo sintético 7E.4 para Windows, desde la raíz del repositorio. Sin destinos externos."""
import io
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import psycopg
from psycopg import sql

if not __debug__:
    raise RuntimeError("Ejecutar sin -O")
PG = Path("C:/Program Files/PostgreSQL/18/bin")
BASE = "bd0a102e79d3652aafd6e714725973d093c13909"
NUEVO = "9145457dfaef3a81735c78a78f765e798ba56533"
INICIO = """
from finanzas.tests import *
from presupuestos.models import Presupuesto, PartidaPresupuestaria
x = LibroMixin()
x.setUpTestData()
ayer = date(x.hoy.year-1, 12, 31)
previo = Ejercicio.objects.create(organizacion=x.org, nombre="Anterior",
    fecha_inicio=ayer.replace(month=1, day=1), fecha_fin=ayer)
TasaCambio.objects.create(fecha=ayer, valor=D("80"), fuente="bcv")
x.mov("ingreso", "200", fecha=ayer, uuid_cliente=uuid.uuid4())
previo.cerrado = True
previo.save(update_fields=["cerrado"])
x.mov("ingreso", "40", descripcion="Control corte A", uuid_cliente=uuid.uuid4())
x.mov("ingreso", "70", cuenta=x.cuenta_b, org=x.org_b, membresia=x.director_b,
      concepto=None, descripcion="Control corte B", uuid_cliente=uuid.uuid4())
p = Presupuesto.objects.create(organizacion=x.org, caja=x.caja, ejercicio=x.ejercicio, moneda="USD")
PartidaPresupuestaria.objects.create(organizacion=x.org, presupuesto=p, concepto=x.c_egreso, monto_mensual=D("50"))
"""
COMUN = """
from finanzas.tests import *
from personal.services import asignar, saldo
from finanzas import ajustes
from types import SimpleNamespace
hoy = timezone.localdate()
a, b = [Membresia.objects.get(user__username="dir_"+s) for s in ("a","b")]
ca, cb = [Cuenta.objects.get(organizacion=m.organizacion, moneda="USD") for m in (a,b)]
original = Movimiento.objects.get(organizacion=a.organizacion, ejercicio__cerrado=True)
"""
NOVEDADES = COMUN + """
for m, cuenta, importe, tipo in [(a,ca,15,"ingreso"),(b,cb,10,"egreso")]:
    mov = Movimiento(organizacion=m.organizacion, tipo=tipo, fecha=hoy, cuenta=cuenta,
        concepto=Concepto.objects.get(organizacion=m.organizacion, tipo=tipo),
        monto=D(importe), uuid_cliente=uuid.uuid4())
    registrar_movimiento(mov, membresia=m)
asignar(destino=a, cuenta=ca, monto=D(30), fecha=hoy,
    concepto=Concepto.objects.get(organizacion=a.organizacion,tipo="egreso"), nota="Control", actor=a)
req = SimpleNamespace(organizacion=a.organizacion, membresia=a, user=a.user)
s = ajustes.solicitar(req,original.pk,clave=CLAVE,uuid_cliente=uuid.uuid4(),fecha=hoy,
    clase="reducir",monto=D(5),motivo="Simulacion corte",comprobante="Sim-01")
ajustes.resolver(req,s.pk,clave=CLAVE,aprobar=True,observacion="Prueba",confirmar=True)
assert RegistroAuditoria.objects.filter(modelo="AjusteCierre", objeto_id=s.pk).count() == 2
"""
CONTROL = COMUN + """
valores = saldo_cuenta(ca), saldo_cuenta(cb), *saldo(a), saldo_cuenta(ca,original.fecha)
print("USD A/B, personal VES/USD, A al cierre", *valores)
assert valores == ESPERADO, valores
"""


def foto(db):
    tablas = db.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1")
    return {t: db.execute(sql.SQL("SELECT to_jsonb(f)::text FROM {} f ORDER BY 1")
                          .format(sql.Identifier(t))).fetchall() for t, in tablas.fetchall()}


def verificar(db, patron):
    db.execute("SET CONSTRAINTS ALL IMMEDIATE")
    assert not db.execute("SELECT 1 FROM pg_constraint WHERE NOT convalidated AND contype='f'").fetchone()
    assert not db.execute("""SELECT uuid_cliente FROM finanzas_movimiento WHERE uuid_cliente IS NOT NULL
                          GROUP BY uuid_cliente HAVING count(*)>1""").fetchone()
    assert not db.execute("""SELECT 1 FROM finanzas_movimiento m JOIN finanzas_cuenta c ON m.cuenta_id=c.id
                          WHERE m.organizacion_id<>c.organizacion_id""").fetchone()
    assert db.execute("""SELECT count(*) FROM personal_movimientopersonal p JOIN finanzas_movimiento m
        ON m.id=p.origen_id AND p.organizacion_id=m.organizacion_id AND p.monto=m.monto""").fetchone() == (1,)
    assert db.execute("""SELECT count(*) FROM finanzas_ajustecierre a JOIN finanzas_movimiento m
        ON m.id=a.original_id AND a.organizacion_id=m.organizacion_id
        WHERE a.estado='aprobado' AND a.neto=-5 AND a.monto_ves=400""").fetchone() == (1,)
    assert db.execute("SELECT count(*) FROM finanzas_movimiento").fetchone() == (6,)
    actual = foto(db)
    assert actual == patron, [t for t in actual if actual[t] != patron[t]]


def ensayo(root, port, pw):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PG","ARCA_","RAILWAY_"))}
    env.update(PGHOST="127.0.0.1", PGPORT=str(port), PGUSER="ensayo7", PGPASSWORD=pw,
               DJANGO_SETTINGS_MODULE="config.settings.test", ALLOWED_HOSTS="localhost,127.0.0.1",
               SECRET_KEY=secrets.token_hex(48), PYTHONUTF8="1", PYTHONPATH="")
    for sha in (BASE, NUEVO):
        with zipfile.ZipFile(io.BytesIO(subprocess.check_output(["git","archive","--format=zip",sha]))) as archivo:
            assert ".env" not in archivo.namelist()
            archivo.extractall(root / sha)

    def pg(util, *args, data=b""):
        return subprocess.run([PG / (util+".exe"), *args], input=data, env=env, stdout=subprocess.PIPE,
                              check=True, timeout=120).stdout

    def conexion(nombre):
        db = psycopg.connect(host="127.0.0.1", port=port, dbname=nombre, user="ensayo7", password=pw, autocommit=True)
        assert 180000 <= db.info.server_version < 190000
        assert Path(db.execute("SHOW data_directory").fetchone()[0]).resolve() == (root / "pg").resolve()
        return db

    def django(nombre, sha, codigo=None):
        opciones = ["shell", "-c", "import sys;exec(sys.stdin.read())"] if codigo else ["migrate","--noinput"]
        entorno = dict(env, DATABASE_URL=f"postgresql://ensayo7:{pw}@127.0.0.1:{port}/{nombre}")
        def ejecutar(args):
            return subprocess.run([sys.executable, "manage.py", *args], cwd=root/sha, env=entorno,
                                  input=(codigo or "").encode(), stdout=subprocess.PIPE,
                                  check=True, timeout=120).stdout.decode()
        salida = ejecutar(opciones)
        if codigo:
            print(*[l for l in salida.splitlines() if l.startswith("USD")], flush=True)
        else:
            ejecutar(["migrate","--check"])
            print(nombre, "migraciones aplicadas", salida.count("... OK"), flush=True)

    def restaurar(nombre, data):
        assert data.startswith(b"PGDMP")
        pg("createdb", nombre)
        pg("pg_restore", "--single-transaction","--exit-on-error","--no-owner","--no-privileges","-d",nombre,data=data)

    with conexion("postgres") as db:
        print("PostgreSQL", db.info.server_version)
    pg("createdb","origen")
    django("origen", BASE)
    django("origen", BASE, INICIO)
    corte = pg("pg_dump","-Fc","origen")
    restaurar("operativa", corte)
    django("operativa", NUEVO)
    django("operativa", NUEVO, CONTROL.replace("ESPERADO","(290,70,0,0,250)"))
    django("operativa", NUEVO, NOVEDADES)
    sano = CONTROL.replace("ESPERADO","(270,60,3000,30,250)")
    django("operativa", NUEVO, sano)
    with conexion("operativa") as db:
        patron = foto(db)
        with db.transaction():
            verificar(db, patron)
            assert db.execute("""DELETE FROM finanzas_movimiento WHERE descripcion='Control corte A'
                AND organizacion_id=(SELECT id FROM organizaciones_organizacion WHERE nombre='Casa A')
                AND monto=40 AND tipo='ingreso'""").rowcount == 1
    django("operativa", NUEVO, CONTROL.replace("ESPERADO","(230,60,3000,30,250)"))
    incidente = pg("pg_dump","-Fc","operativa")
    restaurar("donante", corte)
    django("donante", NUEVO)
    restaurar("reconstruida", incidente)
    with conexion("donante") as db:
        [(pk, casa, fila)] = db.execute("""SELECT id, organizacion_id, to_jsonb(m)::text FROM finanzas_movimiento m
            WHERE descripcion='Control corte A' AND monto=40 AND organizacion_id=(
            SELECT id FROM organizaciones_organizacion WHERE nombre='Casa A')""").fetchall()
    with conexion("reconstruida") as db:
        def recuperar(objetivo):
            with db.transaction():
                db.execute("LOCK TABLE finanzas_movimiento IN ACCESS EXCLUSIVE MODE")
                n = db.execute("""INSERT INTO finanzas_movimiento SELECT m.*
                    FROM jsonb_populate_record(NULL::finanzas_movimiento,%s::jsonb) m
                    WHERE m.id=%s AND m.organizacion_id=%s ON CONFLICT (id) DO NOTHING""",
                    (fila,pk,casa)).rowcount
                verificar(db, objetivo)
                return n
        danado = foto(db)
        assert [t for t in patron if patron[t] != danado[t]] == ["finanzas_movimiento"]
        assert len(danado["finanzas_movimiento"]) == 5
        try:
            recuperar(danado)
        except AssertionError:
            assert foto(db) == danado
        else:
            raise AssertionError("Faltó revertir la conciliación negativa")
        assert recuperar(patron) == 1
        assert recuperar(patron) == 0
        assert db.execute("""SELECT last_value >= (SELECT max(id) FROM finanzas_movimiento)
                            FROM finanzas_movimiento_id_seq""").fetchone() == (True,)
        print("Tablas idénticas", len(patron), "filas", sum(map(len,patron.values())),
              "rollback OK, recuperadas 1, segundo intento 0", flush=True)
    django("reconstruida", NUEVO, sano)


def main():
    def run(args):
        subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True, timeout=120)

    with tempfile.TemporaryDirectory(prefix="arca7e4-") as tmp:
        root=Path(tmp)
        bin=PG
        pw=secrets.token_hex(30)
        pg=root/'pg'
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            port=s.getsockname()[1]
        pf=root/'init.pw'
        pf.write_text(pw,encoding='ascii')
        run([bin/'initdb.exe','-D',pg,'-A','scram-sha-256','-U','ensayo7',f'--pwfile={pf}','-E','UTF8','--locale=C'])
        pf.unlink()
        run([bin/'pg_ctl.exe','-D',pg,'-l',root/'server.log','-o',f'-p {port} -h 127.0.0.1 -c log_min_error_statement=panic','-w','start'])
        try:
            ensayo(root,port,pw)
        finally:
            run([bin/'pg_ctl.exe','-D',pg,'-m','fast','-w','stop'])
    print('Directorio temporal retirado',not root.exists())


if __name__ == "__main__":
    main()
