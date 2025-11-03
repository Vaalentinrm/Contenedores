import os
import time
import psycopg2
from psycopg2 import OperationalError
from flask import Flask, jsonify, request

app = Flask(__name__)

# --- Configuración de la Base de Datos (CORREGIDA) ---

def read_secret(secret_name_env_var):
    """Lee el contenido de un archivo de secreto de Docker."""
    secret_path = os.environ.get(secret_name_env_var)
    if not secret_path:
        print(f"Error: Variable de entorno {secret_name_env_var} no definida.")
        return None
    try:
        with open(secret_path, 'r') as f:
            # .strip() elimina saltos de línea o espacios
            return f.read().strip() 
    except IOError as e:
        print(f"Error al leer el secreto {secret_path}: {e}")
        return None

# Leemos las variables de entorno que nos da docker-compose
DB_NAME = read_secret('DB_NAME_FILE')
DB_USER = read_secret('DB_USER_FILE') # Esto leerá 'postgres' del archivo
DB_PASS = read_secret('DB_PASS_FILE') # Esto leerá la contraseña
DB_HOST = os.environ.get('DB_HOST', 'db')

# Verificación de que los secretos se leyeron bien
if not all([DB_NAME, DB_USER, DB_PASS]):
    print("Error crítico: Faltan una o más configuraciones de base de datos (DB_NAME, DB_USER, DB_PASS).")
    
# --- El resto del código es el mismo ---

def get_db_connection():
    """Establece conexión con la base de datos."""
    conn = None
    try:
        conn = psycopg2.connect(
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASS,
            host=DB_HOST,
            port="5432"
        )
    except OperationalError as e:
        print(f"Error al conectar a la BBDD: {e}")
    return conn

def init_db():
    """Inicializa la BBDD y crea la tabla si no existe."""
    
    create_table_query = """
    CREATE TABLE IF NOT EXISTS productos (
        sku VARCHAR(50) PRIMARY KEY,
        nombre TEXT,
        stock INTEGER NOT NULL DEFAULT 0
    );
    """
    
    conn = None
    while conn is None:
        conn = get_db_connection()
        if conn is None:
            print("Esperando a que la base de datos esté disponible...")
            time.sleep(2)
            
    try:
        with conn.cursor() as cur:
            cur.execute(create_table_query)
            conn.commit()
            print("Tabla 'productos' verificada/creada con éxito.")
    except Exception as e:
        print(f"Error al crear la tabla: {e}")
    finally:
        if conn:
            conn.close()

@app.route('/')
def hello():
    return jsonify(message="¡Servicio de Inventario funcionando!")

@app.route('/producto', methods=['POST'])
def create_producto():
    data = request.json
    if not data or 'sku' not in data or 'nombre' not in data:
        return jsonify(error="Faltan 'sku' o 'nombre' en el JSON"), 400
    
    stock_inicial = data.get('stock', 0)
    
    try:
        conn = get_db_connection()
        if conn is None:
            return jsonify(error="No se pudo conectar a la BBDD"), 503

        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO productos (sku, nombre, stock) VALUES (%s, %s, %s)",
                (data['sku'], data['nombre'], stock_inicial)
            )
            conn.commit()
        return jsonify(message=f"Producto {data['sku']} creado"), 201
        
    except psycopg2.errors.UniqueViolation:
        return jsonify(error=f"El SKU {data['sku']} ya existe"), 409
    except Exception as e:
        return jsonify(error=f"Error en la base de datos: {e}"), 500
    finally:
        if conn:
            conn.close()

@app.route('/producto/<string:sku>', methods=['GET'])
def get_producto(sku):
    try:
        conn = get_db_connection()
        if conn is None:
            return jsonify(error="No se pudo conectar a la BBDD"), 503

        with conn.cursor() as cur:
            cur.execute("SELECT sku, nombre, stock FROM productos WHERE sku = %s", (sku,))
            producto = cur.fetchone()
            
        if producto:
            return jsonify({'sku': producto[0], 'nombre': producto[1], 'stock': producto[2]}), 200
        else:
            return jsonify(error="Producto no encontrado"), 404
        
    except Exception as e:
        return jsonify(error=f"Error en la base de datos: {e}"), 500
    finally:
        if conn:
            conn.close()

@app.route('/ajustar-stock', methods=['POST'])
def ajustar_stock():
    data = request.json
    if not data or 'sku' not in data or 'cantidad' not in data:
        return jsonify(error="Faltan 'sku' o 'cantidad' en el JSON"), 400

    try:
        cantidad = int(data['cantidad'])
    except ValueError:
        return jsonify(error="'cantidad' debe ser un número entero"), 400
        
    try:
        conn = get_db_connection()
        if conn is None:
            return jsonify(error="No se pudo conectar a la BBDD"), 503

        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE productos 
                SET stock = stock + %s 
                WHERE sku = %s
                RETURNING sku, nombre, stock
                """,
                (cantidad, data['sku'])
            )
            
            producto_actualizado = cur.fetchone()
            conn.commit()
            
        if producto_actualizado:
            return jsonify({
                'message': 'Stock actualizado',
                'producto': {
                    'sku': producto_actualizado[0],
                    'nombre': producto_actualizado[1],
                    'stock': producto_actualizado[2]
                }
            }), 200
        else:
            return jsonify(error=f"SKU {data['sku']} no encontrado"), 404
        
    except Exception as e:
        return jsonify(error=f"Error en la base de datos: {e}"), 500
    finally:
        if conn:
            conn.close()

@app.route('/health')
def health_check():
    try:
        conn = get_db_connection()
        if conn is None:
            raise OperationalError("La conexión retornó None")
        
        with conn.cursor() as cur:
            cur.execute('SELECT 1')
        conn.close()
        
        return jsonify(status="OK", message="Servicio saludable y conectado a la BBDD."), 200
    
    except OperationalError as e:
        return jsonify(status="ERROR", message=f"Error de conexión con la BBDD: {e}"), 503
    except Exception as e:
        return jsonify(status="ERROR", message=f"Error interno: {e}"), 500

if __name__ == '__main__':
    print("Iniciando servicio de inventario...")
    init_db()
    app.run(host='0.0.0.0', port=5000)