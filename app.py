from flask import Flask, request, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import os
import sys

app = Flask(__name__)
app.secret_key = os.urandom(24)  # Para sessões

API_KEY = "COLDCHAIN2024_SEGURO"

basedir = os.path.abspath(os.path.dirname(__file__))
db_path = os.path.join(basedir, 'logistica.db')

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + db_path
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

class Telemetria(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    temp_bme = db.Column(db.Float, nullable=False)
    temp_ds = db.Column(db.Float, default=-999)
    humidade = db.Column(db.Float, nullable=False)
    mq2 = db.Column(db.Integer, nullable=False)
    mq135 = db.Column(db.Integer, nullable=False)
    porta_aberta = db.Column(db.Boolean, nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    data_hora = db.Column(db.DateTime, default=datetime.utcnow)
    cooler_ligado = db.Column(db.Boolean, default=False)
    servo_pos = db.Column(db.Integer, default=0)
    alerta_intrusao = db.Column(db.Boolean, default=False)

class ComandoPorta(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    destravar = db.Column(db.Boolean, nullable=False)
    executado = db.Column(db.Boolean, default=False)
    data_criacao = db.Column(db.DateTime, default=datetime.utcnow)

# ============================================
# INICIALIZAÇÃO DO BANCO (SEM DESTRUIR DADOS)
# ============================================

try:
    with app.app_context():
        db.create_all()
        print("Banco de dados pronto!", file=sys.stderr)

        # Verifica se já existe dado de teste
        if not Telemetria.query.first():
            teste = Telemetria(
                temp_bme=25.5,
                temp_ds=24.0,
                humidade=60.0,
                mq2=100,
                mq135=150,
                porta_aberta=False,
                latitude=-8.83,
                longitude=13.24,
                cooler_ligado=False,
                servo_pos=90,  # 90 = trancado
                alerta_intrusao=False
            )
            db.session.add(teste)
            db.session.commit()
            print("Dado de teste inserido", file=sys.stderr)

except Exception as e:
    print(f"Erro no banco: {e}", file=sys.stderr)

# ============================================
# ROTAS DE AUTENTICAÇÃO (NOVAS)
# ============================================

@app.route('/api/auth/verificar', methods=['POST'])
def verificar_auth():
    """Verifica se a API Key está correta - usada pelo frontend no login"""
    try:
        dados = request.get_json()
        if not dados:
            return jsonify({"erro": "JSON invalido"}), 400

        chave = dados.get('api_key', '').strip()

        if chave == API_KEY:
            return jsonify({
                "status": "autorizado",
                "mensagem": "Acesso permitido"
            }), 200
        else:
            return jsonify({
                "status": "negado",
                "erro": "Chave de acesso incorreta"
            }), 401

    except Exception as e:
        return jsonify({"erro": str(e)}), 500

@app.route('/api/auth/check', methods=['GET'])
def check_auth():
    """Verifica se sessão está ativa (opcional)"""
    return jsonify({"autenticado": True})

# ============================================
# ROTAS PÚBLICAS (FRONTEND - SEM API KEY)
# ============================================

@app.route('/')
def index():
    return jsonify({
        "status": "Backend Cold Chain - Online!",
        "endpoints": [
            "POST /api/auth/verificar - Login",
            "POST /api/telemetria (requer X-API-Key)",
            "GET /api/telemetria/ultimo (publico)",
            "POST /api/comando/porta (publico)",
            "GET /api/comando/porta/pendente (requer X-API-Key)",
            "GET /dashboard"
        ]
    })

@app.route('/dashboard')
def dashboard():
    try:
        caminho = os.path.join(basedir, 'index.html')
        if not os.path.exists(caminho):
            return jsonify({"erro": "index.html nao encontrado", "caminho": caminho}), 404

        with open(caminho, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        return jsonify({"erro": str(e)}), 500

# ============================================
# ROTA PROTEGIDA (ESP32 - REQUER X-API-Key)
# ============================================

@app.route('/api/telemetria', methods=['POST'])
def receber_dados():
    # Apenas ESP32 precisa enviar API Key
    if request.headers.get('X-API-Key') != API_KEY:
        return jsonify({"erro": "Nao autorizado - API Key invalida ou em falta"}), 401

    try:
        dados = request.get_json()
        if not dados:
            return jsonify({"erro": "JSON invalido"}), 400

        lat = dados.get('lat') or dados.get('latitude')
        lng = dados.get('lng') or dados.get('longitude')

        if lat is None or lng is None:
            return jsonify({"erro": "Latitude/longitude em falta"}), 400

        nova = Telemetria(
            temp_bme=float(dados.get('temp_bme', -999)),
            temp_ds=float(dados.get('temp_ds', -999)),
            humidade=float(dados.get('hum', -999)),
            mq2=int(dados.get('mq2', 0)),
            mq135=int(dados.get('mq135', 0)),
            porta_aberta=bool(dados.get('porta', False)),
            latitude=float(lat),
            longitude=float(lng),
            cooler_ligado=bool(dados.get('cooler', False)),
            servo_pos=int(dados.get('servo_pos', 90)),  # Default 90 = trancado
            alerta_intrusao=bool(dados.get('alerta_intrusao', False))
        )

        db.session.add(nova)
        db.session.commit()
        return jsonify({"mensagem": "Dados recebidos", "id": nova.id}), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({"erro": str(e)}), 500

# ============================================
# ROTAS PÚBLICAS (FRONTEND - SEM AUTENTICAÇÃO)
# ============================================

@app.route('/api/telemetria/ultimo', methods=['GET'])
def ultimo():
    """Público - Frontend pode acessar sem API Key"""
    try:
        dado = Telemetria.query.order_by(Telemetria.data_hora.desc()).first()
        if not dado:
            return jsonify({"erro": "Sem dados"}), 404

        return jsonify({
            "temp_bme": dado.temp_bme,
            "temp_ds": dado.temp_ds,
            "humidade": dado.humidade,
            "mq2": dado.mq2,
            "mq135": dado.mq135,
            "porta_aberta": dado.porta_aberta,
            "latitude": dado.latitude,
            "longitude": dado.longitude,
            "cooler_ligado": dado.cooler_ligado,
            "servo_pos": dado.servo_pos,
            "alerta_intrusao": dado.alerta_intrusao,
            "data_hora": dado.data_hora.isoformat()
        })
    except Exception as e:
        return jsonify({"erro": str(e)}), 500

@app.route('/api/comando/porta', methods=['POST'])
def comando_porta():
    """Público - Frontend pode enviar comando sem API Key"""
    try:
        dados = request.get_json()
        if not dados:
            return jsonify({"erro": "JSON invalido"}), 400

        acao = dados.get("acao")
        if acao not in ["destravar", "travar"]:
            return jsonify({"erro": "Acao invalida"}), 400

        cmd = ComandoPorta(destravar=(acao == "destravar"), executado=False)
        db.session.add(cmd)
        db.session.commit()
        return jsonify({"status": "Comando criado", "acao": acao, "id": cmd.id})
    except Exception as e:
        db.session.rollback()
        return jsonify({"erro": str(e)}), 500

# ============================================
# ROTA PROTEGIDA (ESP32 - REQUER X-API-Key)
# ============================================

@app.route('/api/comando/porta/pendente', methods=['GET'])
def comando_pendente():
    """Protegido - Apenas ESP32 pode ler comandos pendentes"""
    if request.headers.get('X-API-Key') != API_KEY:
        return jsonify({"erro": "Nao autorizado - API Key invalida ou em falta"}), 401

    try:
        cmd = ComandoPorta.query.filter_by(executado=False).order_by(ComandoPorta.data_criacao.asc()).first()
        if not cmd:
            return jsonify({"comando": None})

        cmd.executado = True
        db.session.commit()
        return jsonify({
            "comando": "destravar" if cmd.destravar else "travar",
            "id": cmd.id
        })
    except Exception as e:
        return jsonify({"erro": str(e)}), 500

@app.route('/teste')
def teste():
    return jsonify({"status": "OK", "banco": "Funcionando"})

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0')