"""A-86. Proteger también las escrituras masivas que no pasan por Model.save."""
from django.db import migrations


# Cada referencia se comprueba antes y después. FOR SHARE serializa contra el
# cierre sin bloquear otras lecturas. Todos los identificadores son constantes.
REFERENCIAS = {
    "finanzas_movimiento": ("r.ejercicio_id", "r.organizacion_id", "r.fecha"),
    "finanzas_traslado": ("r.ejercicio_id", "r.organizacion_id", "r.fecha"),
    "finanzas_eventotransferencia": ("r.ejercicio_id", "NULL", "r.fecha"),
    "presupuestos_presupuesto": ("r.ejercicio_id", "r.organizacion_id", "NULL"),
    "presupuestos_partidapresupuestaria": (
        "(SELECT ejercicio_id FROM presupuestos_presupuesto WHERE id=r.presupuesto_id)", "r.organizacion_id", "NULL"),
    "finanzas_anticipo": (
        "(SELECT ejercicio_id FROM finanzas_movimiento WHERE id=r.entrega_id)", "r.organizacion_id", "NULL"),
    "finanzas_anticipo_gastos": (
        "(SELECT m.ejercicio_id FROM finanzas_anticipo a JOIN finanzas_movimiento m ON m.id=a.entrega_id "
        "WHERE a.id=r.anticipo_id)", "NULL", "NULL"),
    "finanzas_arqueo": ("NULL", "r.organizacion_id", "r.fecha"),
}


def guardia(tabla, campos):
    ejercicio, casa, fecha = campos
    validar = f"PERFORM arca_verificar_cierre({ejercicio}, {casa}, {fecha});"
    if tabla == "finanzas_anticipo_gastos":
        validar += """
        PERFORM arca_verificar_cierre((SELECT ejercicio_id FROM finanzas_movimiento
            WHERE id=r.movimiento_id), NULL, NULL);"""
    if tabla == "finanzas_anticipo":
        validar += """
        PERFORM arca_verificar_cierre(NULL, r.organizacion_id, r.fecha);
        PERFORM arca_verificar_cierre(NULL, r.organizacion_id, r.fecha_rendicion);"""
    return f"""
CREATE FUNCTION arca_guardar_{tabla}() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r {tabla}%ROWTYPE;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        r := OLD;
        {validar}
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    r := NEW;
    {validar}
    RETURN NEW;
END $$;
CREATE TRIGGER arca_cierre BEFORE INSERT OR UPDATE OR DELETE ON {tabla}
    FOR EACH ROW EXECUTE FUNCTION arca_guardar_{tabla}();
"""


SQL = """
CREATE FUNCTION arca_verificar_cierre(eid bigint, casa bigint, dia date)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE e organizaciones_ejercicio%ROWTYPE;
BEGIN
    IF casa IS NULL AND eid IS NOT NULL THEN
        SELECT organizacion_id INTO casa FROM organizaciones_ejercicio WHERE id=eid;
    END IF;
    -- Una operación anterior también puede cambiar el saldo de un cierre posterior.
    FOR e IN SELECT * FROM organizaciones_ejercicio
        WHERE id=eid OR (organizacion_id=casa AND dia <= fecha_fin)
        ORDER BY id FOR SHARE
    LOOP
        IF e.cerrado OR (e.id=eid AND (e.organizacion_id <> casa OR dia NOT BETWEEN e.fecha_inicio AND e.fecha_fin))
            OR (e.id<>eid AND dia BETWEEN e.fecha_inicio AND e.fecha_fin) THEN
            RAISE EXCEPTION 'Ejercicio cerrado o incompatible' USING ERRCODE='23514';
        END IF;
    END LOOP;
END $$;

CREATE FUNCTION arca_conservar() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'El historial financiero se conserva' USING ERRCODE='23514';
END $$;

CREATE TRIGGER arca_cierre BEFORE UPDATE OR DELETE ON organizaciones_ejercicio
    FOR EACH ROW WHEN (OLD.cerrado) EXECUTE FUNCTION arca_conservar();
CREATE TRIGGER arca_cierre BEFORE UPDATE OR DELETE ON finanzas_transferencia
    FOR EACH ROW EXECUTE FUNCTION arca_conservar();
CREATE TRIGGER arca_evento BEFORE UPDATE OR DELETE ON finanzas_eventotransferencia
    FOR EACH ROW EXECUTE FUNCTION arca_conservar();

CREATE FUNCTION arca_saldo_inicial() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (TG_OP='INSERT' AND NEW.saldo_inicial=0) OR
       (TG_OP='UPDATE' AND OLD.saldo_inicial=NEW.saldo_inicial AND OLD.organizacion_id=NEW.organizacion_id
        AND ((OLD.moneda, OLD.caja_id)=(NEW.moneda, NEW.caja_id) OR
             (OLD.saldo_inicial=0 AND NOT EXISTS (SELECT FROM finanzas_movimiento WHERE cuenta_id=OLD.id)
              AND NOT EXISTS (SELECT FROM finanzas_traslado WHERE OLD.id IN (cuenta_origen_id, cuenta_destino_id))
              AND NOT EXISTS (SELECT FROM finanzas_eventotransferencia WHERE cuenta_id=OLD.id)
              AND NOT EXISTS (SELECT FROM finanzas_arqueo WHERE cuenta_id=OLD.id)))) OR
       (TG_OP='DELETE' AND OLD.saldo_inicial=0) THEN
        RETURN COALESCE(NEW, OLD);
    END IF;
    PERFORM id FROM organizaciones_ejercicio WHERE organizacion_id IN (OLD.organizacion_id,NEW.organizacion_id)
        ORDER BY id FOR SHARE;
    IF EXISTS (SELECT FROM organizaciones_ejercicio WHERE cerrado
               AND organizacion_id IN (OLD.organizacion_id,NEW.organizacion_id)) THEN
        RAISE EXCEPTION 'Saldo inicial protegido por cierre' USING ERRCODE='23514';
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER arca_saldo BEFORE INSERT OR UPDATE OR DELETE ON finanzas_cuenta
    FOR EACH ROW EXECUTE FUNCTION arca_saldo_inicial();
""" + "".join(guardia(tabla, campos) for tabla, campos in REFERENCIAS.items())

REVERSA = "".join(
    f"DROP TRIGGER arca_cierre ON {tabla}; DROP FUNCTION arca_guardar_{tabla}();"
    for tabla in REFERENCIAS
) + """
DROP TRIGGER arca_saldo ON finanzas_cuenta;
DROP FUNCTION arca_saldo_inicial();
DROP TRIGGER arca_cierre ON organizaciones_ejercicio;
DROP TRIGGER arca_cierre ON finanzas_transferencia;
DROP TRIGGER arca_evento ON finanzas_eventotransferencia;
DROP FUNCTION arca_conservar();
DROP FUNCTION arca_verificar_cierre(bigint, bigint, date);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("finanzas", "0005_transferencia_eventotransferencia_and_more"),
        ("organizaciones", "0009_membresia_consulta_personal_ajena_and_more"),
        ("presupuestos", "0001_initial"),
    ]
    operations = [migrations.RunSQL(SQL, REVERSA)]
