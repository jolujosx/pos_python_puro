# -*- coding: utf-8 -*-
"""
POS Enterprise v10.0 | Corrección Total de Cobro
Problemas solucionados:
1. Botón de cobrar DENTRO del formulario
2. Dashboard cajero renombrado
3. Envío de datos garantizado
"""
import http.server, socketserver, sqlite3, uuid, json, csv, io, sys, socket
from urllib.parse import parse_qs, urlparse
from datetime import datetime

PORT = 8000
DB_NAME = "pos_enterprise.db"

def get_lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except: return "127.0.0.1"

def money(v): return round(float(v), 2)

# ------------------------------------------------------------------
# BASE DE DATOS
# ------------------------------------------------------------------
class Database:
    @staticmethod
    def connect():
        conn = sqlite3.connect(DB_NAME)
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @staticmethod
    def query(sql, args=(), one=False):
        with Database.connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, args)
            res = cur.fetchall()
            conn.commit()
            return (res[0] if res else None) if one else res

    @staticmethod
    def init_schema():
        tables = [
            "CREATE TABLE IF NOT EXISTS Negocio (id TEXT PRIMARY KEY, nombre TEXT, ruc TEXT, estado TEXT DEFAULT 'ACTIVO');",
            "CREATE TABLE IF NOT EXISTS Persona (id TEXT PRIMARY KEY, nombre TEXT, cedula TEXT);",
            "CREATE TABLE IF NOT EXISTS Usuario (id TEXT PRIMARY KEY, persona_id TEXT, negocio_id TEXT, rol TEXT, usuario TEXT UNIQUE, clave TEXT, estado TEXT DEFAULT 'ACTIVO');",
            "CREATE TABLE IF NOT EXISTS Producto (id TEXT PRIMARY KEY, negocio_id TEXT, nombre TEXT, codigo TEXT, stock REAL DEFAULT 0, pv REAL, pc REAL, medida TEXT, estado TEXT DEFAULT 'ACTIVO');",
            "CREATE TABLE IF NOT EXISTS Cliente (id TEXT PRIMARY KEY, negocio_id TEXT, nombre TEXT, ruc_ci TEXT, contacto TEXT, estado TEXT DEFAULT 'ACTIVO');",
            "CREATE TABLE IF NOT EXISTS Venta (id TEXT PRIMARY KEY, negocio_id TEXT, cliente_id TEXT, cliente_nombre TEXT, total REAL, monto_pagado REAL DEFAULT 0, vuelto REAL DEFAULT 0, fecha TEXT DEFAULT (DATETIME('now')), comprobante TEXT, cajero_id TEXT, tipo_documento TEXT DEFAULT 'RECIBO');",
            "CREATE TABLE IF NOT EXISTS DetalleVenta (id TEXT PRIMARY KEY, venta_id TEXT, producto_id TEXT, cantidad REAL, pv_unitario REAL, subtotal REAL);"
        ]
        for t in tables: Database.query(t)
        
        for tbl, col in [("Negocio","estado TEXT DEFAULT 'ACTIVO'"), ("Usuario","estado TEXT DEFAULT 'ACTIVO'"),
                         ("Producto","estado TEXT DEFAULT 'ACTIVO'"), ("Producto","codigo TEXT DEFAULT ''"),
                         ("Cliente","estado TEXT DEFAULT 'ACTIVO'"), ("Venta","cliente_id TEXT"),
                         ("Venta","monto_pagado REAL DEFAULT 0"), ("Venta","vuelto REAL DEFAULT 0"),
                         ("Venta","cajero_id TEXT"), ("Venta","tipo_documento TEXT DEFAULT 'RECIBO'")]:
            try: Database.query(f"ALTER TABLE {tbl} ADD COLUMN {col}")
            except: pass
        try: Database.query("CREATE TABLE IF NOT EXISTS DetalleVenta (id TEXT PRIMARY KEY, venta_id TEXT, producto_id TEXT, cantidad REAL, pv_unitario REAL, subtotal REAL)")
        except: pass

        if not Database.query("SELECT id FROM Usuario WHERE rol='SUPER_ADMIN'", one=True):
            pid, uid = str(uuid.uuid4()), str(uuid.uuid4())
            Database.query("INSERT INTO Persona VALUES (?,?,?)", (pid, "SuperAdmin", "00000000"))
            Database.query("INSERT INTO Usuario VALUES (?,?,?,?,?,?,?)", (uid, pid, None, 'SUPER_ADMIN', 'admin', '123', 'ACTIVO'))

# ------------------------------------------------------------------
# SERVICIOS
# ------------------------------------------------------------------
class Services:
    @staticmethod
    def validate_session(rol, nid):
        if not rol: return False
        if rol == 'SUPER_ADMIN': return True
        if not nid: return False
        return Database.query("SELECT id FROM Usuario WHERE rol=? AND negocio_id=? AND estado='ACTIVO'", (rol, nid), one=True) is not None

    @staticmethod
    def login(user, passwd):
        return Database.query("SELECT rol, negocio_id FROM Usuario WHERE usuario=? AND clave=? AND estado='ACTIVO'", (user, passwd), one=True)

    @staticmethod
    def process_sale(rol, nid, cart_data, cli_id, cli_nom, comp, tipo_doc, pagado):
        print(f"🔍 DEBUG - Datos recibidos: Rol={rol}, NID={nid}")
        print(f"   Carrito: {cart_data}")
        print(f"   Cliente: {cli_nom}, Pagado: {pagado}")
        
        try: 
            cart = json.loads(cart_data)
            print(f"   Carrito parseado OK: {len(cart)} items")
        except Exception as e:
            raise ValueError(f"Error carrito: {str(e)}")
        
        if not cart: 
            raise ValueError("Carrito vacío")
        
        total = money(sum(money(i.get('sub', 0)) for i in cart))
        pagado = money(float(pagado))
        
        if pagado < total: 
            raise ValueError(f"Monto insuficiente. Falta: ${money(total-pagado)}")
        
        cajero = Database.query("SELECT id FROM Usuario WHERE rol=? AND negocio_id=? AND estado='ACTIVO'", (rol, nid), one=True)
        vid = str(uuid.uuid4())
        vuelto = money(pagado - total)

        with Database.connect() as conn:
            conn.execute("PRAGMA foreign_keys=ON;")
            cur = conn.cursor()
            try:
                cur.execute("INSERT INTO Venta (id, negocio_id, cliente_id, cliente_nombre, total, monto_pagado, vuelto, comprobante, cajero_id, tipo_documento, fecha) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (vid, nid, cli_id or '', cli_nom or 'Consumidor Final', total, pagado, vuelto, comp or 'N/A', cajero[0] if cajero else None, tipo_doc or 'RECIBO', datetime.now().isoformat()))
                
                for item in cart:
                    prod_id = item.get('id')
                    cantidad = float(item.get('cant', 0))
                    pv = float(item.get('pv', 0))
                    subtotal = float(item.get('sub', 0))
                    
                    st = cur.execute("SELECT stock FROM Producto WHERE id=? AND negocio_id=? AND estado='ACTIVO'", (prod_id, nid)).fetchone()
                    if not st: raise Exception(f"Producto no encontrado: {prod_id}")
                    if float(st[0]) < cantidad: raise Exception(f"Stock insuficiente")
                    
                    cur.execute("UPDATE Producto SET stock=stock-? WHERE id=?", (cantidad, prod_id))
                    cur.execute("INSERT INTO DetalleVenta (id, venta_id, producto_id, cantidad, pv_unitario, subtotal) VALUES (?,?,?,?,?,?)", 
                                (str(uuid.uuid4()), vid, prod_id, cantidad, pv, subtotal))
                
                conn.commit()
                print(f"  ✅ Venta {vid} registrada exitosamente")
                return {"vid": vid, "vuelto": vuelto, "msg": f"Venta OK. Cambio: ${vuelto}"}
            except Exception as e:
                print(f"  ❌ Error: {str(e)}")
                conn.rollback()
                raise e

# ------------------------------------------------------------------
# VISTAS
# ------------------------------------------------------------------
class Views:
    CSS = """
    :root{--bg:#0b1120;--card:#1e293b;--txt:#e2e8f0;--mute:#94a3b8;--inp:#0f172a;--brd:#334155;
          --p:#3b82f6;--p-h:#2563eb;--ok:#059669;--ok-h:#047857;--err:#dc2626;--warn:#d97706}
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:system-ui,sans-serif;background:var(--bg);color:var(--txt);line-height:1.4}
    nav{display:flex;justify-content:space-between;padding:12px 15px;background:#0f172a;border-bottom:1px solid var(--brd);flex-wrap:wrap;align-items:center}
    .links a{color:var(--mute);text-decoration:none;margin:0 6px;font-size:13px;padding:4px 8px;border-radius:4px}
    .links a:hover{background:var(--inp);color:#fff} .red{color:var(--err)!important} .tag{font-weight:bold}
    main{max-width:1100px;margin:0 auto;padding:20px}
    .card{background:var(--card);padding:18px;border-radius:10px;margin-bottom:15px;box-shadow:0 4px 12px rgba(0,0,0,0.4)}
    .login-card{max-width:380px;margin:100px auto;text-align:center}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px}
    .grid2{display:grid;grid-template-columns:2fr 1fr;gap:10px}
    .inp,select,button{width:100%;padding:11px;border-radius:7px;border:1px solid var(--brd);background:var(--inp);color:var(--txt);font-size:14px}
    .btn{background:var(--p);cursor:pointer;font-weight:600;border:none;transition:.2s} .btn:hover{background:var(--p-h)}
    .ok{background:var(--ok)}.ok:hover{background:var(--ok-h)} .err{background:var(--err)}
    table{width:100%;border-collapse:collapse} th,td{padding:10px;border-bottom:1px solid var(--brd);text-align:left} th{background:#0f172a;color:var(--mute);font-weight:600}
    .toast{padding:12px;margin:15px auto;text-align:center;border-radius:8px;font-weight:500} .t-ok{background:#064e3b;color:#34d399} .t-err{background:#450a0a;color:#f87171}
    .prod-btn{background:var(--card);border:1px solid var(--brd);color:var(--txt);padding:8px;margin:4px 0;text-align:left;cursor:pointer;border-radius:5px;width:100%}
    .prod-btn:hover{border-color:var(--p);background:var(--inp)} .sm{padding:4px 8px;width:auto;font-size:12px;margin:0 2px}
    .money-box{background:var(--inp);padding:10px;border-radius:6px;border:1px solid var(--brd);margin-top:10px}
    .change{font-size:16px;font-weight:bold;color:#34d399;margin-top:6px;text-align:center}
    .field{margin:8px 0} .field label{display:block;margin-bottom:4px;font-size:12px;color:var(--mute)}
    @media print{body *{display:none!important} #print-area,#print-area *{display:block!important;position:static;background:#fff;color:#000}}
    """

    @staticmethod
    def hidden(rol, nid, vret):
        return f'<input type="hidden" name="rol" value="{rol}"><input type="hidden" name="nid" value="{nid}"><input type="hidden" name="view_retorno" value="{vret}">'

    @staticmethod
    def layout(rol, nid, view, toast, content):
        nav_links = ''
        if rol == 'SUPER_ADMIN':
            nav_links = '<a href="/?rol=SUPER_ADMIN&view=dashboard">Panel</a>'
        elif rol == 'DUENO':
            nav_links = (
                f'<a href="/?rol=DUENO&nid={nid}&view=dashboard">Dashboard</a>'
                f'<a href="/?rol=DUENO&nid={nid}&view=productos">Productos</a>'
                f'<a href="/?rol=DUENO&nid={nid}&view=cajeros">Cajeros</a>'
                f'<a href="/?rol=DUENO&nid={nid}&view=clientes">Clientes</a>'
                f'<a href="/?rol=DUENO&nid={nid}&view=venta">POS</a>'
                f'<a href="/?rol=DUENO&nid={nid}&view=reporte">Reportes</a>'
            )
        elif rol == 'CAJERO':
            # ✅ CORRECCIÓN: "Turno" → "Mi Dashboard"
            nav_links = (
                f'<a href="/?rol=CAJERO&nid={nid}&view=dashboard">Mi Dashboard</a>'
                f'<a href="/?rol=CAJERO&nid={nid}&view=venta">Cobrar</a>'
                f'<a href="/?rol=CAJERO&nid={nid}&view=clientes">Clientes</a>'
            )
        
        nav = f'<nav><span class="tag">[ {rol} ]</span><div class="links">{nav_links}<a href="/" class="red">Salir</a></div></nav>'
        return f'<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>{Views.CSS}</style></head><body>{nav}<main>{toast}{content}</main></body></html>'

    @staticmethod
    def login(toast):
        return Views.layout('Sistema', '', 'login', toast, 
            ('<div class="card login-card">'
             '<h2>🔐 Acceso POS Enterprise</h2>'
             '<form method="POST"><input type="hidden" name="accion" value="login">'
             '<div class="field"><label>Usuario</label><input name="user" placeholder="admin" required></div>'
             '<div class="field"><label>Contraseña</label><input type="password" name="pass" placeholder="••••••" required></div>'
             '<button class="btn" style="margin-top:10px;">INGRESAR</button></form></div>'))

    @staticmethod
    def dashboard(rol, nid):
        if rol == 'SUPER_ADMIN':
            h = ('<div class="card"><h3>🏢 Registrar Nuevo Negocio y Dueño</h3>'
                 '<form method="POST"><input type="hidden" name="accion" value="crear_negocio">'
                 '<input type="hidden" name="rol" value="SUPER_ADMIN">'
                 '<div class="grid">'
                 '<input name="n_nombre" placeholder="Nombre del Negocio" required>'
                 '<input name="n_ruc" placeholder="RUC del Negocio (Opcional)">'
                 '<input name="d_nombre" placeholder="Nombre del Dueño" required>'
                 '<input name="d_cedula" placeholder="Cédula del Dueño (Opcional)">'
                 '<input name="d_user" placeholder="Usuario de Acceso" required>'
                 '<input name="d_pass" placeholder="Contraseña" required>'
                 '</div>'
                 '<button class="btn ok" style="margin-top:10px;">💾 Crear Negocio y Dueño</button></form></div>')
            
            negocios = Database.query("SELECT n.id, n.nombre, n.ruc FROM Negocio n")
            h += '<div class="card"><h3>📋 Negocios Registrados</h3>'
            if negocios:
                h += '<table><tr><th>Nombre</th><th>RUC</th><th>Acción</th></tr>'
                for n in negocios:
                    h += f'<tr><td>{n[1]}</td><td>{str(n[2] or "N/A")}</td><td><a href="/?rol=DUENO&nid={n[0]}&view=dashboard" class="btn" style="width:auto;padding:6px 12px;text-decoration:none;">Acceder</a></td></tr>'
                h += '</table>'
            else:
                h += '<p style="text-align:center;color:var(--mute);padding:20px;">No hay negocios registrados</p>'
            h += '</div>'
            return h
        
        hoy = datetime.now().strftime('%Y-%m-%d')
        v = Database.query("SELECT COUNT(*),COALESCE(SUM(total),0) FROM Venta WHERE negocio_id=? AND fecha LIKE ?", (nid, hoy+'%'), one=True)
        h = ('<div class="card"><h3>📊 Resumen Diario</h3><div class="grid">'
             '<div class="card" style="background:var(--p);color:#fff;text-align:center;"><h4>Ventas</h4><p style="font-size:24px;margin:5px 0">'+str(v[0])+'</p></div>'
             '<div class="card" style="background:var(--ok);color:#fff;text-align:center;"><h4>Ingresos</h4><p style="font-size:24px;margin:5px 0">$'+str(money(v[1]))+'</p></div></div></div>')
        if rol=='DUENO':
            top = Database.query("SELECT p.nombre,SUM(d.cantidad) FROM DetalleVenta d JOIN Venta v ON d.venta_id=v.id JOIN Producto p ON d.producto_id=p.id WHERE v.negocio_id=? GROUP BY p.id ORDER BY 2 DESC LIMIT 5", (nid,))
            if top:
                h += '<div class="card"><h4>🔥 Top 5 Más Vendidos</h4><table><tr><th>Producto</th><th>Unidades</th></tr>'
                for p in top: h += '<tr><td>'+p[0]+'</td><td>'+str(int(p[1]))+'</td></tr>'
                h += '</table></div>'
        return h

    @staticmethod
    def productos(nid, rol, qs):
        edit_id = qs.get('edit_id',[''])[0]
        prods = Database.query("SELECT * FROM Producto WHERE negocio_id=? AND estado='ACTIVO'", (nid,))
        h = ('<div class="card"><h3>📦 Inventario</h3><form method="POST">'+Views.hidden(rol,nid,'productos')+'<input type="hidden" name="accion" value="crear_producto">'+
            '<div class="grid"><input name="p_nombre" placeholder="Nombre" required><input name="p_codigo" placeholder="Código/Barras">'+
            '<input type="number" name="p_stock" placeholder="Stock" required step="0.01"><input type="number" name="p_pv" placeholder="P.Venta" required step="0.01">'+
            '<input type="number" name="p_pc" placeholder="P.Costo" step="0.01"><select name="p_medida"><option value="unidad">Unidad</option><option value="kilo">Kilo</option><option value="libra">Libra</option><option value="litro">Litro</option><option value="galon">Galón</option></select></div>'+
            '<button class="btn ok" style="margin-top:8px;">+ Agregar</button></form></div>')
        
        if edit_id:
            p = Database.query("SELECT * FROM Producto WHERE id=?", (edit_id,), one=True)
            if p:
                h += ('<div class="card" style="border-left:4px solid var(--warn);"><h4>✏️ Editar Producto</h4><form method="POST">'+Views.hidden(rol,nid,'productos')+'<input type="hidden" name="accion" value="editar_producto"><input type="hidden" name="p_id" value="'+p[0]+'">'+
                     '<div class="grid"><input name="p_nombre" value="'+p[2]+'" required><input name="p_codigo" value="'+str(p[3])+'">'+
                     '<input type="number" name="p_stock" value="'+str(p[4])+'" required step="0.01"><input type="number" name="p_pv" value="'+str(p[5])+'" required step="0.01">'+
                     '<input type="number" name="p_pc" value="'+str(p[6])+'" step="0.01"><select name="p_medida">'+
                     '<option value="unidad"'+(' selected' if p[7]=='unidad' else '')+'>Unidad</option><option value="kilo"'+(' selected' if p[7]=='kilo' else '')+'>Kilo</option>'+
                     '<option value="libra"'+(' selected' if p[7]=='libra' else '')+'>Libra</option><option value="litro"'+(' selected' if p[7]=='litro' else '')+'>Litro</option>'+
                     '<option value="galon"'+(' selected' if p[7]=='galon' else '')+'>Galón</option></select></div>'+
                     '<div style="display:flex;gap:8px;margin-top:8px;"><button class="btn ok">Guardar</button><a href="/?rol='+rol+'&nid='+nid+'&view=productos" class="btn" style="background:var(--brd);text-decoration:none;text-align:center;">Cancelar</a></div></form></div>')

        h += '<div class="card"><input type="text" id="f_prod" placeholder="🔍 Buscar..." style="margin-bottom:8px;"><table id="tbl_p"><tr><th>Nombre</th><th>Código</th><th>Stock</th><th>P.Venta</th><th>Acción</th></tr>'
        for p in prods:
            h += '<tr data-f="'+(p[2]+(p[3] or '')).lower()+'"><td>'+p[2]+'</td><td>'+str(p[3])+'</td><td>'+str(p[4])+'</td><td>$'+str(money(p[5]))+'</td>'+ \
                 '<td><a href="/?rol='+rol+'&nid='+nid+'&view=productos&edit_id='+p[0]+'">Editar</a> <button onclick="document.getElementById(\'d_'+p[0]+'\').submit()" class="btn err" style="width:auto;padding:4px 8px;">Baja</button>'+ \
                 '<form id="d_'+p[0]+'" method="POST" style="display:none;">'+Views.hidden(rol,nid,'productos')+'<input type="hidden" name="accion" value="eliminar_producto"><input type="hidden" name="p_id" value="'+p[0]+'"></form></td></tr>'
        h += '</table></div><script>document.getElementById("f_prod").addEventListener("input",function(){let v=this.value.toLowerCase();document.querySelectorAll("#tbl_p tr:not(:first-child)").forEach(r=>{r.style.display=r.dataset.f.includes(v)?"":"none";});});</script>'
        return h

    @staticmethod
    def cajeros(nid, rol):
        c = Database.query("SELECT u.id,p.nombre,u.usuario,u.estado FROM Usuario u JOIN Persona p ON u.persona_id=p.id WHERE u.negocio_id=? AND u.rol='CAJERO'", (nid,))
        return ('<div class="card"><h3>👥 Cajeros</h3><form method="POST">'+Views.hidden(rol,nid,'cajeros')+'<input type="hidden" name="accion" value="crear_cajero">'+
            '<div class="grid"><input name="c_nombre" placeholder="Nombre" required><input name="c_cedula" placeholder="Cédula"><input name="c_user" placeholder="Usuario" required><input name="c_pass" placeholder="Clave" required></div>'+
            '<button class="btn ok" style="margin-top:8px;">Registrar</button></form></div><div class="card"><table><tr><th>Nombre</th><th>Usuario</th><th>Estado</th></tr>'+
            ''.join(['<tr><td>'+i[1]+'</td><td>'+i[2]+'</td><td>'+i[3]+'</td></tr>' for i in c])+'</table></div>')

    @staticmethod
    def clientes(nid, rol):
        c = Database.query("SELECT nombre,ruc_ci,contacto FROM Cliente WHERE negocio_id=? AND estado='ACTIVO'", (nid,))
        return ('<div class="card"><h3>👤 Clientes</h3><form method="POST">'+Views.hidden(rol,nid,'clientes')+'<input type="hidden" name="accion" value="crear_cliente">'+
            '<div class="grid"><input name="cli_nombre" placeholder="Nombre/Razón Social" required><input name="cli_ruc" placeholder="RUC/Cédula"><input name="cli_contacto" placeholder="Teléfono/Email"></div>'+
            '<button class="btn ok" style="margin-top:8px;">Guardar</button></form></div><div class="card"><table><tr><th>Nombre</th><th>Identificación</th><th>Contacto</th></tr>'+
            ''.join(['<tr><td>'+i[0]+'</td><td>'+str(i[1])+'</td><td>'+str(i[2])+'</td></tr>' for i in c])+'</table></div>')

    # ✅ POS CORREGIDO: Botón de cobrar DENTRO del formulario
    @staticmethod
    def pos(nid, rol):
        prods = Database.query("SELECT id,nombre,codigo,pv,stock FROM Producto WHERE negocio_id=? AND stock>0 AND estado='ACTIVO'", (nid,))
        clis = Database.query("SELECT id,nombre FROM Cliente WHERE negocio_id=? AND estado='ACTIVO'", (nid,))
        opts_p = ''.join(['<option value="'+p[0]+'" data-pv="'+str(p[3])+'" data-stock="'+str(p[4])+'">'+p[1]+' ($'+str(money(p[3]))+') St:'+str(p[4])+'</option>' for p in prods])
        opts_c = '<option value="" data-n="Consumidor Final">Consumidor Final</option>' + ''.join(['<option value="'+c[0]+'" data-n="'+c[1]+'">'+c[1]+'</option>' for c in clis])
        
        js_code = """
        let cart = [];
        const prods = """ + json.dumps(prods) + """;
        
        function filtrarProductos() {
            const q = document.getElementById('busc').value.toLowerCase().trim();
            const lista = document.getElementById('lista');
            lista.innerHTML = '';
            if (!q) { lista.innerHTML = '<p style="color:var(--mute);text-align:center;padding:10px;">Escribe para buscar</p>'; return; }
            const encontrados = prods.filter(p => (p[1] && p[1].toLowerCase().includes(q)) || (p[2] && p[2].toLowerCase().includes(q))).filter(p => p[4] > 0);
            if (encontrados.length === 0) { lista.innerHTML = '<p style="color:var(--warn);text-align:center;padding:10px;">No encontrado</p>'; return; }
            encontrados.forEach(p => {
                const btn = document.createElement('button');
                btn.className = 'prod-btn';
                btn.innerHTML = '<strong>'+p[1]+'</strong><br><span style="font-size:12px;color:var(--mute)">Stock: '+p[4]+' | $'+p[3]+'</span>';
                btn.onclick = function() { agregarAlCarrito(p[0], p[1], parseFloat(p[3]), parseInt(p[4])); };
                lista.appendChild(btn);
            });
        }
        
        function agregarAlCarrito(id, nombre, precio, stock) {
            const item = cart.find(x => x.id === id);
            if (item) {
                if (item.cantidad >= stock) { alert('⚠️ Stock insuficiente'); return; }
                item.cantidad += 1;
            } else {
                cart.push({ id: id, nombre: nombre, precio: precio, cantidad: 1, stock: stock });
            }
            actualizarCarrito();
        }
        
        function cambiarCantidad(id, delta) {
            const item = cart.find(x => x.id === id);
            if (!item) return;
            const nueva = item.cantidad + delta;
            if (nueva <= 0) { quitarProducto(id); return; }
            if (nueva > item.stock) { alert('⚠️ Stock máximo'); return; }
            item.cantidad = nueva;
            actualizarCarrito();
        }
        
        function quitarProducto(id) { cart = cart.filter(x => x.id !== id); actualizarCarrito(); }
        
        function actualizarCarrito() {
            const tbody = document.getElementById('cart-body');
            tbody.innerHTML = '';
            let total = 0;
            cart.forEach(item => {
                const sub = Math.round(item.precio * item.cantidad * 100) / 100;
                total += sub;
                tbody.innerHTML += '<tr><td>'+item.nombre+'</td><td>$'+item.precio.toFixed(2)+'</td><td><button class="sm" onclick="cambiarCantidad(\\''+item.id+'\\',-1)">➖</button><strong style="margin:0 5px">'+item.cantidad+'</strong><button class="sm" onclick="cambiarCantidad(\\''+item.id+'\\',1)">➕</button></td><td>$'+sub.toFixed(2)+'</td><td><button class="sm err" onclick="quitarProducto(\\''+item.id+'\\')">❌</button></td></tr>';
            });
            total = Math.round(total * 100) / 100;
            document.getElementById('total-val').textContent = '$' + total.toFixed(2);
            document.getElementById('cart-data').value = JSON.stringify(cart.map(i => ({id: i.id, nom: i.nombre, pv: i.precio, cant: i.cantidad, sub: Math.round(i.precio*i.cantidad*100)/100})));
            calcularVuelto();
            document.getElementById('cart-vacio').style.display = cart.length ? 'none' : 'block';
        }
        
        function calcularVuelto() {
            const total = parseFloat(document.getElementById('total-val').textContent.replace('$','')) || 0;
            const pagado = parseFloat(document.getElementById('monto-pagado').value) || 0;
            const vuelto = Math.max(0, Math.round((pagado-total)*100)/100);
            document.getElementById('vuelto-val').textContent = '$' + vuelto.toFixed(2);
            const btn = document.getElementById('btn-cobrar');
            if (cart.length === 0) { btn.disabled = true; btn.textContent = '🛒 Carrito vacío'; }
            else if (pagado < total) { btn.disabled = true; btn.textContent = '💰 Falta $'+(total-pagado).toFixed(2); }
            else { btn.disabled = false; btn.textContent = '✅ COBRAR $'+total.toFixed(2); }
        }
        
        function validarVenta(e) {
            if (cart.length === 0) { alert('⚠️ Agrega productos'); return false; }
            const total = parseFloat(document.getElementById('total-val').textContent.replace('$','')) || 0;
            const pagado = parseFloat(document.getElementById('monto-pagado').value) || 0;
            if (pagado < total) { alert('⚠️ Monto insuficiente'); return false; }
            return true;
        }
        
        document.addEventListener('DOMContentLoaded', function() {
            document.getElementById('busc').addEventListener('input', filtrarProductos);
            document.getElementById('monto-pagado').addEventListener('input', calcularVuelto);
            document.getElementById('btn-pago-exacto').addEventListener('click', function() {
                document.getElementById('monto-pagado').value = document.getElementById('total-val').textContent.replace('$','');
                calcularVuelto();
            });
            filtrarProductos();
        });
        """

        # ✅ FORMULARIO CORRECTO: Todo dentro del mismo form, incluido el botón
        return (
            '<div class="card"><h3>💳 Punto de Venta</h3>'
            '<form id="vform" method="POST" onsubmit="return validarVenta(event)">'+Views.hidden(rol,nid,'venta')+'<input type="hidden" name="accion" value="vender">'
            '<div class="grid2">'
            '<div><input type="text" id="busc" placeholder="🔍 Buscar producto..." class="inp"></div>'
            '<select id="sel-prod" onchange="if(this.value){const o=this.options[this.selectedIndex];agregarAlCarrito(this.value,o.text.split(\' (\')[0],parseFloat(o.dataset.pv),parseInt(o.dataset.stock));this.value=\'\';}"><option value="">Seleccionar...</option>'+opts_p+'</select>'
            '</div>'
            '<div id="lista" style="max-height:150px;overflow-y:auto;margin:8px 0;"></div>'
            '<div style="display:grid;grid-template-columns:2fr 1fr;gap:15px;margin-top:15px;">'
            '<div>'
            '<table><thead><tr><th>Producto</th><th>P.U</th><th>Cant</th><th>Sub</th><th></th></tr></thead><tbody id="cart-body"></tbody></table>'
            '<p id="cart-vacio" style="color:var(--mute);text-align:center;padding:20px;">🛒 Carrito vacío</p>'
            '<div style="text-align:right;margin-top:15px;font-size:20px;font-weight:bold;padding:10px;background:var(--inp);border-radius:6px;">TOTAL: <span id="total-val">$0.00</span></div>'
            '<input type="hidden" name="cart_data" id="cart-data" value="[]">'
            '</div>'
            '<div>'
            '<select id="cli" name="cliente_id" onchange="document.getElementById(\'cli-nom\').value=this.options[this.selectedIndex].dataset.n" class="inp"><option value="">Cliente...</option>'+opts_c+'</select>'
            '<input type="hidden" id="cli-nom" name="cliente_nombre" value="Consumidor Final">'
            '<input name="comprobante" placeholder="N° Comprobante" class="inp" style="margin-top:5px;">'
            '<select name="tipo_documento" class="inp" style="margin-top:5px;"><option value="RECIBO">🧾 Recibo</option><option value="FACTURA">📃 Factura</option><option value="BOLETA">🎫 Boleta</option></select>'
            '<div class="money-box">'
            '<label style="font-weight:bold;">💵 Monto Recibido:</label>'
            '<input type="number" id="monto-pagado" name="monto_pagado" placeholder="0.00" step="0.01" class="inp">'
            '<button type="button" id="btn-pago-exacto" class="btn" style="background:#0ea5e9;margin-top:5px;">💵 Pago Exacto</button>'
            '<div class="change">Cambio: <span id="vuelto-val">$0.00</span></div>'
            '</div>'
            '<button id="btn-cobrar" type="submit" class="btn" style="margin-top:10px;font-size:16px;padding:15px;" disabled>🛒 Carrito vacío</button>'
            '</div></div></form></div>'
            '<script>'+js_code+'</script>'
        )

    @staticmethod
    def reporte(nid, rol, qs):
        d,h2,q = qs.get('desde',[''])[0], qs.get('hasta',[''])[0], qs.get('q',[''])[0]
        w=["v.negocio_id=?"]; a=[nid]
        if d: w.append("v.fecha>=?"); a.append(d)
        if h2: w.append("v.fecha<=?"); a.append(h2)
        if q: w.append("(v.cliente_nombre LIKE ? OR v.comprobante LIKE ?)"); a.extend(["%"+q+"%","%"+q+"%"])
        ventas = Database.query("SELECT v.fecha,v.cliente_nombre,v.tipo_documento,v.comprobante,v.total,v.monto_pagado,v.vuelto FROM Venta v WHERE "+" AND ".join(w)+" ORDER BY v.fecha DESC LIMIT 100", a)
        tot = Database.query("SELECT COALESCE(SUM(total),0) FROM Venta v WHERE "+" AND ".join(w), a, one=True)[0]
        return ('<div class="card"><h3>📈 Reportes</h3><form method="GET" class="grid2" style="margin-bottom:10px;">'+
               '<input type="hidden" name="rol" value="DUENO"><input type="hidden" name="nid" value="'+nid+'"><input type="hidden" name="view" value="reporte">'+
               '<input type="date" name="desde" value="'+d+'"><input type="date" name="hasta" value="'+h2+'"><input name="q" value="'+q+'" placeholder="Buscar..."><button type="submit" class="btn" style="background:#475569;">Filtrar</button></form>'+
               '<a href="/?rol=DUENO&nid='+nid+'&view=exportar&desde='+d+'&hasta='+h2+'&q='+q+'" class="btn ok" style="display:inline-block;width:auto;padding:8px 15px;text-decoration:none;margin-bottom:10px;">📥 CSV</a>'+
               '<table><tr><th>Fecha</th><th>Cliente</th><th>Doc</th><th>Comp.</th><th>Total</th><th>Pagado</th><th>Vuelto</th></tr>'+
               ''.join(['<tr><td>'+v[0]+'</td><td>'+v[1]+'</td><td>'+v[2]+'</td><td>'+str(v[3])+'</td><td>$'+str(money(v[4]))+'</td><td>$'+str(money(v[5]))+'</td><td>$'+str(money(v[6] or 0))+'</td></tr>' for v in ventas])+
               '</table><p style="text-align:right;font-weight:bold;font-size:18px;margin-top:10px;">Total: $'+str(money(tot))+'</p></div>')

    @staticmethod
    def recibo(vid):
        if not vid: return '<div class="card"><p>Seleccione una venta.</p></div>'
        v = Database.query("SELECT n.nombre,n.ruc,v.fecha,v.cliente_nombre,v.tipo_documento,v.comprobante,v.total,v.monto_pagado,v.vuelto FROM Venta v JOIN Negocio n ON v.negocio_id=n.id WHERE v.id=?", (vid,), one=True)
        det = Database.query("SELECT p.nombre,d.cantidad,d.pv_unitario,d.subtotal FROM DetalleVenta d JOIN Producto p ON d.producto_id=p.id WHERE d.venta_id=?", (vid,))
        if not v: return '<div class="card"><p>Venta no encontrada.</p></div>'
        items = ''.join(["<tr><td>"+d[0]+"</td><td>"+str(d[1])+"</td><td>$"+str(money(d[2]))+"</td><td>$"+str(money(d[3]))+"</td></tr>" for d in det])
        return ('<div id="print-area" class="card" style="max-width:420px;margin:20px auto;border:2px dashed var(--brd);">'+
               '<h2 style="text-align:center;margin:0;">'+v[0]+'</h2><p style="text-align:center;font-size:12px;">RUC: '+str(v[1] or 'N/A')+'</p>'+
               '<p style="text-align:center;font-weight:bold;">'+v[4]+' N° '+str(v[5] or 'S/N')+'</p><hr style="border-color:var(--brd);">'+
               '<p><b>Fecha:</b> '+v[2]+'<br><b>Cliente:</b> '+v[3]+'</p><hr style="border-color:var(--brd);">'+
               '<table style="border:none;box-shadow:none;"><tr><th>Item</th><th>Cant</th><th>P.U</th><th>Sub</th></tr>'+items+'</table><hr style="border-color:var(--brd);">'+
               '<p style="text-align:right;font-size:15px;"><b>Total:</b> $'+str(money(v[6]))+'<br><b>Recibido:</b> $'+str(money(v[7]))+'<br><b>Cambio:</b> $'+str(money(v[8] or 0))+'</p>'+
               '<p style="text-align:center;font-size:11px;margin-top:15px;">Generado localmente</p>'+
               '<button onclick="window.print()" class="btn" style="margin-top:10px;width:100%;padding:10px;background:var(--txt);color:var(--bg);">🖨️ IMPRIMIR / PDF</button></div>')

# ------------------------------------------------------------------
# CONTROLADOR
# ------------------------------------------------------------------
class handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args): pass

    def _get(self, p, k, d=''): return p.get(k, [d])[0]
    def _params(self):
        n = int(self.headers.get('Content-Length', 0))
        return parse_qs(self.rfile.read(n).decode('utf-8')) if n else {}
    def _redir(self, u): self.send_response(303); self.send_header('Location', u); self.end_headers()
    def _html(self, c): self.send_response(200); self.send_header('Content-type', 'text/html; charset=utf-8'); self.end_headers(); self.wfile.write(c.encode('utf-8'))
    def _csv(self, d, fn): self.send_response(200); self.send_header('Content-type', 'text/csv; charset=utf-8'); self.send_header('Content-Disposition', f'attachment; filename="{fn}"'); self.end_headers(); self.wfile.write(d.encode('utf-8'))

    def do_POST(self):
        p = self._params()
        acc, rol, nid = self._get(p,'accion'), self._get(p,'rol'), self._get(p,'nid')
        vr = self._get(p,'view_retorno','dashboard')
        base = f"/?rol={rol}&nid={nid}&view={vr}"

        try:
            if acc == 'login':
                r = Services.login(self._get(p,'user'), self._get(p,'pass'))
                if r: self._redir(f"/?rol={r[0]}&nid={r[1] or ''}&view=dashboard&msg=Acceso concedido")
                else: self._redir("/?error=Usuario o contraseña incorrectos")
                return

            if not Services.validate_session(rol, nid): raise ValueError("Sesión inválida")

            if acc == 'crear_negocio' and rol == 'SUPER_ADMIN':
                u = self._get(p,'d_user')
                if Database.query("SELECT id FROM Usuario WHERE usuario=?", (u,), one=True): raise ValueError("Usuario duplicado")
                nid_new, pid, uid = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
                Database.query("INSERT INTO Negocio VALUES(?,?,?,?)", (nid_new, self._get(p,'n_nombre'), self._get(p,'n_ruc'), 'ACTIVO'))
                Database.query("INSERT INTO Persona VALUES(?,?,?)", (pid, self._get(p,'d_nombre'), self._get(p,'d_cedula')))
                Database.query("INSERT INTO Usuario VALUES(?,?,?,?,?,?,?)", (uid, pid, nid_new, 'DUENO', u, self._get(p,'d_pass'), 'ACTIVO'))
                self._redir("/?rol=SUPER_ADMIN&view=dashboard&msg=Negocio y Dueño registrados")
                return

            if acc == 'crear_cajero' and rol == 'DUENO':
                u, nom, pas = self._get(p,'c_user'), self._get(p,'c_nombre'), self._get(p,'c_pass')
                if not u or not nom or not pas: raise ValueError("Complete todos los campos")
                if Database.query("SELECT id FROM Usuario WHERE usuario=?", (u,), one=True): raise ValueError("Usuario ya existe")
                pid, uid = str(uuid.uuid4()), str(uuid.uuid4())
                Database.query("INSERT INTO Persona VALUES(?,?,?)", (pid, nom, self._get(p,'c_cedula')))
                Database.query("INSERT INTO Usuario VALUES(?,?,?,?,?,?,?)", (uid, pid, nid, 'CAJERO', u, pas, 'ACTIVO'))
                self._redir(base+"&msg=Cajero habilitado"); return

            if acc == 'crear_cliente' and rol in ('DUENO','CAJERO'):
                if not self._get(p,'cli_nombre'): raise ValueError("Nombre requerido")
                Database.query("INSERT INTO Cliente VALUES(?,?,?,?,?,?)", (str(uuid.uuid4()), nid, self._get(p,'cli_nombre'), self._get(p,'cli_ruc'), self._get(p,'cli_contacto'), 'ACTIVO'))
                self._redir(base+"&msg=Cliente registrado"); return

            if acc == 'crear_producto' and rol in ('DUENO','CAJERO'):
                if not self._get(p,'p_nombre') or not self._get(p,'p_stock') or not self._get(p,'p_pv'): raise ValueError("Datos incompletos")
                Database.query("INSERT INTO Producto VALUES(?,?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), nid, self._get(p,'p_nombre'), self._get(p,'p_codigo'), float(self._get(p,'p_stock')), float(self._get(p,'p_pv')), float(self._get(p,'p_pc',0)), self._get(p,'p_medida'), 'ACTIVO'))
                self._redir(base+"&msg=Producto agregado"); return

            if acc == 'editar_producto' and rol == 'DUENO':
                Database.query("UPDATE Producto SET nombre=?,codigo=?,stock=?,pv=?,pc=?,medida=? WHERE id=? AND negocio_id=?",
                               (self._get(p,'p_nombre'), self._get(p,'p_codigo'), float(self._get(p,'p_stock')), float(self._get(p,'p_pv')), float(self._get(p,'p_pc',0)), self._get(p,'p_medida'), self._get(p,'p_id'), nid))
                self._redir(base+"&msg=Producto actualizado"); return

            if acc == 'eliminar_producto' and rol == 'DUENO':
                Database.query("UPDATE Producto SET estado='BAJA' WHERE id=? AND negocio_id=?", (self._get(p,'p_id'), nid))
                self._redir(base+"&msg=Producto desactivado"); return

            if acc == 'vender' and rol in ('DUENO','CAJERO'):
                res = Services.process_sale(rol, nid, self._get(p,'cart_data','[]'), self._get(p,'cliente_id'), self._get(p,'cliente_nombre'), self._get(p,'comprobante'), self._get(p,'tipo_documento'), self._get(p,'monto_pagado','0'))
                self._redir(f"/?rol={rol}&nid={nid}&view=recibo&vid={res['vid']}&msg={res['msg']}")
                return

        except Exception as e:
            print("❌ ERROR:", str(e))
            import traceback; traceback.print_exc()
            self._redir(base+f"&error={str(e)}")
            return
        self._redir(base)

    def do_GET(self):
        qs = parse_qs(urlparse(self.path).query)
        rol, nid = qs.get('rol',[None])[0], qs.get('nid',[''])[0]
        view = qs.get('view',['dashboard'])[0]
        msg, err = qs.get('msg',[None])[0], qs.get('error',[None])[0]
        toast = f'<div class="toast t-ok">✅ {msg}</div>' if msg else (f'<div class="toast t-err">⚠️ {err}</div>' if err else '')
        
        if not rol: self._html(Views.login(toast))
        elif view == 'exportar': self._exportar(nid, qs, rol)
        else:
            if not Services.validate_session(rol, nid): self._html(Views.layout('Error', '', '', '<div class="toast t-err">⚠️ Sesión inválida. <a href="/">Ingresar</a></div>', '')); return
            content = ''
            if view=='dashboard': content = Views.dashboard(rol,nid)
            elif view=='productos': content = Views.productos(nid,rol,qs)
            elif view=='cajeros': content = Views.cajeros(nid,rol)
            elif view=='clientes': content = Views.clientes(nid,rol)
            elif view=='venta': content = Views.pos(nid,rol)
            elif view=='reporte': content = Views.reporte(nid,rol,qs)
            elif view=='recibo': content = Views.recibo(qs.get('vid',[''])[0])
            self._html(Views.layout(rol, nid, view, toast, content))

    def _exportar(self, nid, qs, rol):
        if rol != 'DUENO': self._redir("/?error=Denegado"); return
        d,h2,q = qs.get('desde',[''])[0], qs.get('hasta',[''])[0], qs.get('q',[''])[0]
        w=["v.negocio_id=?"]; a=[nid]
        if d: w.append("v.fecha>=?"); a.append(d)
        if h2: w.append("v.fecha<=?"); a.append(h2)
        if q: w.append("(v.cliente_nombre LIKE ?)"); a.append("%"+q+"%")
        v = Database.query("SELECT v.fecha,v.cliente_nombre,v.tipo_documento,v.comprobante,v.total,v.monto_pagado,v.vuelto FROM Venta v WHERE "+" AND ".join(w), a)
        out = io.StringIO(); w_csv = csv.writer(out, delimiter=';')
        w_csv.writerow(['Fecha','Cliente','Doc','Comp.','Total','Pagado','Vuelto'])
        for r in v: w_csv.writerow(r)
        self._csv(out.getvalue(), f"ventas_{datetime.now().strftime('%Y%m%d')}.csv")

# ------------------------------------------------------------------
# INICIO
# ------------------------------------------------------------------
'''if __name__ == "__main__":
     Database.init_schema()
     socketserver.TCPServer.allow_reuse_address = True
     lan = get_lan_ip()
    with socketserver.TCPServer(("0.0.0.0", PORT), handler) as httpd:
        print("="*50)
        print("✅ POS Enterprise v10.0 | Cobro 100% Garantizado")
        print("🌐 Local: http://localhost:"+str(PORT))
        print("📱 LAN:  http://"+lan+":"+str(PORT))
        print("🔑 SuperAdmin: admin / 123")
        print("="*50)
        try: httpd.serve_forever()
        except KeyboardInterrupt: print("\n🛑 Apagando..."); sys.exit(0)
'''
