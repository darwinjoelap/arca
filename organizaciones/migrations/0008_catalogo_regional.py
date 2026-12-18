from django.db import migrations


def sembrar(region, Tipo):
    completos = ["puede_registrar_ingresos", "puede_registrar_egresos", "puede_ver_presupuesto",
                 "puede_ver_movimientos", "puede_gestionar_inventario", "puede_ver_reportes",
                 "tiene_cuenta_personal"]
    for i, nombre in enumerate(("Director", "Subdirector", "Secretario", "Residente",
                                "Supernumerario", "Cooperador")):
        Tipo.objects.create(region=region, codigo=nombre.lower(), nombre=nombre,
                            residente=i < 4, acceso=i < 4,
                            permisos=completos if i < 3 else completos[-1:] if i == 3 else [])


def publicar(casa, tipo, Local):
    # Identificador local de compatibilidad. Una coincidencia de nombre nunca vincula datos.
    if tipo.codigo == "director":
        return
    nombre = tipo.nombre
    n = 0
    while Local.objects.filter(organizacion=casa, nombre__iexact=nombre).exists():
        n += 1
        nombre = f"{tipo.nombre[:36]} · regional {n}"
    Local.objects.create(organizacion=casa, compartido=tipo, nombre=nombre,
                         tiene_cuenta_personal="tiene_cuenta_personal" in tipo.permisos,
                         **{p: True for p in tipo.permisos if p != "tiene_cuenta_personal"})


def inicializar(apps, schema_editor):
    Tipo = apps.get_model("regiones", "TipoCompartido")
    Local = apps.get_model("organizaciones", "TipoMiembro")
    for region in apps.get_model("regiones", "Region").objects.all():
        sembrar(region, Tipo)
        for casa in apps.get_model("organizaciones", "Organizacion").objects.filter(region=region):
            for tipo in Tipo.objects.filter(region=region):
                publicar(casa, tipo, Local)


class Migration(migrations.Migration):
    dependencies = [("organizaciones", "0007_tipomiembro_compartido_and_more")]
    operations = [migrations.RunPython(inicializar)]
