# 🛒 POS Enterprise v10.0
> **Sistema de Punto de Venta Profesional** | 100% Offline/LAN | Zero Dependencies | Python & SQLite

Sistema POS/ERP ligero, seguro y de alto rendimiento para comercios, ferreterías y restaurantes. Arquitectura modular, transacciones ACID, interfaz responsiva y **cero dependencias externas**. Listo para producción en Termux, Linux, Windows o servidores locales.

---

## ✨ Características Clave
- 🔐 **Roles Estrictos**: `SUPER_ADMIN` (gestión global), `DUENO` (inventario, cajeros, reportes), `CAJERO` (solo ventas y clientes).
- 📦 **Inventario Dinámico**: CRUD con código de barras, stock, precios, medidas y alertas de stock bajo.
- 💳 **POS Inteligente**: Carrito en tiempo real, validación de stock, cálculo automático de vuelto, atajos `F2` (cobrar) / `F4` (limpiar).
- 🧾 **Documentación Fiscal**: Emisión de Recibo, Factura o Boleta con formato optimizado para impresión térmica/PDF (`@media print`).
- 📊 **Reportes & CSV**: Dashboard diario, filtros por fecha/cliente, exportación financiera con desglose de vuelto.
- 🔒 **ACID & Precisión**: Transacciones atómicas con rollback, cálculos financieros exactos (`round(x,2)`), aislamiento por `negocio_id`.
- 🌐 **Offline-First**: SQLite local, detección automática de IP LAN, sin llamadas a internet.

---

## 🏗️ Arquitectura
| Capa | Responsabilidad |
|------|----------------|
| **Repository** | Abstracción SQLite, migraciones, consultas parametrizadas |
| **Service Layer** | Reglas de negocio, validación, transacciones ACID |
| **Controller** | Enrutamiento HTTP, middleware de sesión, manejo de errores |
| **View/Template** | HTML/CSS/JS inline, UI modo oscuro, responsive |

✅ **Zero Dependencies**: Solo `stdlib` Python (`http.server`, `sqlite3`, `json`, `csv`, `uuid`, `socket`)  
✅ **Seguridad**: RBAC, eliminación lógica, parámetros SQL seguros, validación dual (frontend/backend)

---

## 🚀 Instalación Rápida
```bash
# 1. Descargar/Ejecutar
python app.py

# 2. Acceder
Local: http://localhost:8000
LAN:   http://<IP_DEL_SERVIDOR>:8000

# 3. Credenciales Iniciales
Usuario: admin
Clave:   123
