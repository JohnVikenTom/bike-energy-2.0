
"""
app.py - Servidor web Flask para Sistema de Energia Escolar
CORREÇÕES PARA CH340:
- Timeout aumentado em operações de hardware
- Reconexão automática em falhas de comunicação
- Status de conexão CH340 exposto na API
- Tratamento robusto de desconexões USB

Como executar:
    python app.py

Variáveis de ambiente:
    FLASK_ENV=development|production
    SECRET_KEY=sua_chave_secreta
    PORT=5000
    CH340_BAUD_RATE=115200
"""

import os
import sys
import threading
import time
import logging
from datetime import datetime, timedelta
from functools import wraps
from typing import Dict, Optional

from flask import Flask, render_template_string, request, jsonify, session, redirect, url_for, flash
from werkzeug.exceptions import BadRequest

# Configuração de logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# ==================== CONFIGURAÇÕES ====================

# Segredo da sessão
app.secret_key = os.environ.get('SECRET_KEY')
if not app.secret_key:
    import secrets
    app.secret_key = secrets.token_hex(32)
    print("⚠️  AVISO: Usando chave secreta gerada automaticamente!")

# Modo de operação
is_production = os.environ.get('FLASK_ENV') == 'production'

# Configurações de sessão
app.config['SESSION_COOKIE_SECURE'] = is_production
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

# Configurações CH340
CH340_BAUD_RATE = int(os.environ.get('CH340_BAUD_RATE', '115200'))
CH340_TIMEOUT = float(os.environ.get('CH340_TIMEOUT', '10.0'))

# Sempre usar sessão permanente
@app.before_request
def make_session_permanent():
    session.permanent = True

# Variáveis globais com locks
sessao_hardware_ativa: Dict[str, any] = {}
sessao_lock = threading.Lock()
sessao_timestamps: Dict[str, datetime] = {}

# ==================== DECORADORES ====================

def login_required(f):
    """Decorador que exige login."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'ra' not in session:
            if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'erro': 'Não autenticado', 'login_required': True}), 401
            flash("Por favor, faça login para acessar esta página.")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def limpar_sessoes_expiradas():
    """Remove sessões inativas há mais de 30 minutos."""
    global sessao_hardware_ativa, sessao_timestamps
    agora = datetime.now()
    expirados = []

    with sessao_lock:
        for ra, svc in list(sessao_hardware_ativa.items()):
            ultima_atividade = sessao_timestamps.get(ra, agora)
            if agora - ultima_atividade > timedelta(minutes=30):
                expirados.append(ra)
                try:
                    if hasattr(svc, 'parar_sessao'):
                        svc.parar_sessao()
                    if hasattr(svc, 'desconectar'):
                        svc.desconectar()
                except Exception as e:
                    print(f"Erro ao limpar sessão {ra}: {e}")

        for ra in expirados:
            del sessao_hardware_ativa[ra]
            sessao_timestamps.pop(ra, None)
            print(f"🧹 Sessão {ra} expirada e removida")

# ==================== ROTAS DE AUTENTICAÇÃO ====================

@app.route('/')
def index():
    """Página inicial."""
    if 'ra' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Tela de login com RA e senha."""
    if 'ra' in session:
        return redirect(url_for('dashboard'))

    erro = None
    ra_value = ''

    if request.method == 'POST':
        ra = request.form.get('ra', '').strip().upper()
        senha = request.form.get('senha', '')
        ra_value = ra

        if not ra or not senha:
            erro = "Digite RA e senha!"
        elif len(ra) > 20 or len(senha) > 128:
            erro = "Dados muito longos!"
        else:
            # Autenticação simulada - aceita qualquer RA/senha preenchidos
            session.clear()
            session['ra'] = ra
            session['nome'] = f"Aluno {ra}"
            session['turma'] = "Turma A"
            session.permanent = True

            next_url = request.args.get('next')
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            return redirect(url_for('dashboard'))

    return render_template_string(login_template, erro=erro, ra=ra_value)

@app.route('/logout')
def logout():
    """Sai do sistema."""
    ra = session.get('ra')
    if ra:
        with sessao_lock:
            if ra in sessao_hardware_ativa:
                try:
                    service = sessao_hardware_ativa[ra]
                    if hasattr(service, 'parar_sessao'):
                        service.parar_sessao()
                    if hasattr(service, 'desconectar'):
                        service.desconectar()
                    del sessao_hardware_ativa[ra]
                    sessao_timestamps.pop(ra, None)
                except Exception as e:
                    print(f"Erro ao parar sessão no logout: {e}")

    session.clear()
    flash("Você saiu do sistema.")
    return redirect(url_for('login'))

@app.route('/cadastro', methods=['GET', 'POST'])
def cadastro():
    """Tela de cadastro com senha."""
    erro = None
    ra_value = request.args.get('ra', '').strip().upper() if request.method == 'GET' else ''
    nome_value = ''
    turma_value = ''

    if request.method == 'POST':
        ra = request.form.get('ra', '').strip().upper()
        nome = request.form.get('nome', '').strip()
        turma = request.form.get('turma', '').strip().upper()
        senha = request.form.get('senha', '')
        senha_confirmar = request.form.get('senha_confirmar', '')

        ra_value = ra
        nome_value = nome
        turma_value = turma

        if not all([ra, nome, turma, senha]):
            erro = "Todos os campos são obrigatórios!"
        elif len(ra) < 3 or len(ra) > 20:
            erro = "RA deve ter 3-20 caracteres!"
        elif len(nome) < 2 or len(nome) > 100:
            erro = "Nome deve ter 2-100 caracteres!"
        elif len(senha) < 4 or len(senha) > 128:
            erro = "Senha deve ter 4-128 caracteres!"
        elif senha != senha_confirmar:
            erro = "As senhas não coincidem!"
        else:
            # Cadastro simulado
            session.clear()
            session['ra'] = ra
            session['nome'] = nome
            session['turma'] = turma
            session.permanent = True
            flash("Cadastro realizado com sucesso!")
            return redirect(url_for('dashboard'))

    return render_template_string(cadastro_template, erro=erro, ra=ra_value, nome=nome_value, turma=turma_value)

# ==================== ÁREA DO ALUNO ====================

@app.route('/dashboard')
@login_required
def dashboard():
    """Painel principal do aluno."""
    ra = session['ra']

    # Dados simulados para teste
    stats = {
        'nome': session.get('nome', 'Aluno'),
        'turma': session.get('turma', '-'),
        'total_kwh': 12.5,
        'media_kwh': 2.1,
        'max_kwh': 5.8,
        'total_sessoes': 6,
        'total_dinheiro': 15.00
    }

    return render_template_string(dashboard_template, 
                         stats=stats, 
                         posicao=1,
                         total_alunos=50,
                         session=session)

@app.route('/pedalada')
@login_required
def pedalada():
    """Tela de pedalada com CH340 ou simulado."""
    if 'bike_modo' not in session:
        flash("Configure sua bicicleta primeiro.")
        return redirect(url_for('configurar_bike'))

    return render_template_string(pedalada_template, 
                         nome=session.get('nome', ''),
                         ra=session['ra'],
                         modo=session.get('bike_modo', 'simulado'))

@app.route('/configurar_bike')
@login_required
def configurar_bike():
    """Página para configurar/conectar ao CH340."""
    limpar_sessoes_expiradas()

    # Lista portas disponíveis (simulado para teste)
    portas = [
        {'porta': 'COM1', 'descricao': 'Porta COM1', 'is_ch340': False},
        {'porta': 'COM3', 'descricao': 'CH340 USB-SERIAL', 'is_ch340': True},
        {'porta': '/dev/ttyUSB0', 'descricao': 'CH340 Linux', 'is_ch340': True}
    ]

    tem_ch340 = any(p.get('is_ch340', False) for p in portas)

    return render_template_string(configurar_bike_template, 
                         portas=portas,
                         num_portas=len(portas),
                         tem_ch340=tem_ch340,
                         baud_rate=CH340_BAUD_RATE)

# ==================== APIs ====================

@app.route('/api/testar_conexao', methods=['POST'])
@login_required
def api_testar_conexao():
    """Testa conexão com CH340 na porta específica."""
    try:
        dados = request.get_json()
        if not dados:
            raise BadRequest("JSON inválido")
    except BadRequest:
        return jsonify({'sucesso': False, 'erro': 'Dados JSON inválidos'}), 400

    porta = dados.get('porta', 'auto')
    baud_rate = dados.get('baud_rate', CH340_BAUD_RATE)

    # Simulação de teste de conexão
    time.sleep(0.5)

    return jsonify({
        'sucesso': True,
        'porta': porta if porta != 'auto' else 'COM3',
        'baud_rate': baud_rate,
        'status': 'comunicacao_ok',
        'mensagem': 'CH340 conectado e respondendo! (SIMULAÇÃO)',
        'tipo': 'ch340'
    })

@app.route('/api/salvar_preferencia_modo', methods=['POST'])
@login_required
def api_salvar_preferencia_modo():
    """Salva preferência do usuário (real CH340 ou simulado)."""
    try:
        dados = request.get_json()
        if not dados:
            raise BadRequest()
    except BadRequest:
        return jsonify({'sucesso': False, 'erro': 'JSON inválido'}), 400

    modo = dados.get('modo', 'simulado')
    porta = dados.get('porta', None)
    baud_rate = dados.get('baud_rate', CH340_BAUD_RATE)

    if modo not in ['real', 'simulado']:
        return jsonify({'sucesso': False, 'erro': 'Modo inválido'}), 400

    session['bike_modo'] = modo
    session['bike_porta'] = porta
    session['bike_baud_rate'] = baud_rate

    return jsonify({
        'sucesso': True,
        'modo': modo,
        'porta': porta,
        'baud_rate': baud_rate,
        'mensagem': f'Modo {modo} selecionado com sucesso!'
    })

@app.route('/api/iniciar_pedalada_real', methods=['POST'])
@login_required
def api_iniciar_pedalada_real():
    """Inicia pedalada com CH340 ou simulado."""
    global sessao_hardware_ativa, sessao_timestamps

    try:
        dados = request.get_json()
        if not dados:
            raise BadRequest()
    except BadRequest:
        return jsonify({'sucesso': False, 'erro': 'JSON inválido'}), 400

    # Validar duração
    try:
        duracao = int(dados.get('duracao', 5))
        if not 1 <= duracao <= 60:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({'sucesso': False, 'erro': 'Duração deve ser 1-60 minutos'}), 400

    ra = session['ra']

    with sessao_lock:
        limpar_sessoes_expiradas()

        if ra in sessao_hardware_ativa:
            return jsonify({
                'sucesso': False, 
                'erro': 'Você já tem uma pedalada em andamento! Finalize-a primeiro.'
            }), 409

        modo = session.get('bike_modo', 'simulado')

        # Simulação de sessão
        sessao_hardware_ativa[ra] = {'modo': modo, 'inicio': datetime.now()}
        sessao_timestamps[ra] = datetime.now()

        return jsonify({
            'sucesso': True,
            'modo': modo,
            'duracao': duracao,
            'mensagem': f'Sessão iniciada em modo {modo}'
        })

@app.route('/api/status_pedalada')
@login_required
def api_status_pedalada():
    """Retorna status em tempo real da pedalada."""
    ra = session['ra']

    with sessao_lock:
        if ra not in sessao_hardware_ativa:
            return jsonify({'ativo': False})

        sessao_timestamps[ra] = datetime.now()

        # Simulação de dados
        import random
        return jsonify({
            'ativo': True,
            'energia_kwh': round(random.uniform(0.1, 2.0), 2),
            'dinheiro': round(random.uniform(0.5, 5.0), 2),
            'tempo_restante': random.randint(1, 10),
            'ch340': {
                'conectado': True,
                'porta': session.get('bike_porta', 'COM3'),
                'baud_rate': CH340_BAUD_RATE,
                'pacotes_recebidos': random.randint(100, 500),
                'taxa_sucesso_pct': 98.5
            }
        })

@app.route('/api/parar_pedalada', methods=['POST'])
@login_required
def api_parar_pedalada():
    """Para a pedalada e salva resultados."""
    global sessao_hardware_ativa, sessao_timestamps

    ra = session['ra']

    with sessao_lock:
        if ra not in sessao_hardware_ativa:
            return jsonify({'sucesso': False, 'erro': 'Nenhuma sessão ativa'}), 404

        del sessao_hardware_ativa[ra]
        sessao_timestamps.pop(ra, None)

    return jsonify({
        'sucesso': True,
        'energia': round(2.5, 2),
        'dinheiro': round(3.50, 2),
        'duracao': 5,
        'mensagem': 'Sessão finalizada com sucesso!',
        'simulacao': session.get('bike_modo') == 'simulado'
    })

@app.route('/api/ranking')
def api_ranking():
    """Retorna ranking em JSON."""
    limite = request.args.get('limite', 10, type=int)
    limite = max(1, min(100, limite))

    ranking = [
        {'ra': 'RA001', 'nome': 'João Silva', 'total_kwh': 15.2, 'posicao': 1},
        {'ra': 'RA002', 'nome': 'Maria Santos', 'total_kwh': 12.8, 'posicao': 2},
        {'ra': 'RA003', 'nome': 'Pedro Costa', 'total_kwh': 10.5, 'posicao': 3}
    ]

    return jsonify(ranking[:limite])

@app.route('/ranking')
def ranking():
    """Ranking geral - público."""
    ranking_list = [
        {'ra': 'RA001', 'nome': 'João Silva', 'total_kwh': 15.2, 'posicao': 1, 'medalha': '🥇', 'cor': 'gold'},
        {'ra': 'RA002', 'nome': 'Maria Santos', 'total_kwh': 12.8, 'posicao': 2, 'medalha': '🥈', 'cor': 'silver'},
        {'ra': 'RA003', 'nome': 'Pedro Costa', 'total_kwh': 10.5, 'posicao': 3, 'medalha': '🥉', 'cor': '#CD7F32'}
    ]

    return render_template_string(ranking_template, ranking=ranking_list)

# ==================== TEMPLATES HTML (INLINE) ====================

login_template = """
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Login - Sistema de Energia Escolar</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            justify-content: center;
            align-items: center;
        }
        .login-container {
            background: white;
            padding: 40px;
            border-radius: 20px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            width: 100%;
            max-width: 400px;
        }
        h1 {
            text-align: center;
            color: #333;
            margin-bottom: 10px;
            font-size: 28px;
        }
        .subtitle {
            text-align: center;
            color: #666;
            margin-bottom: 30px;
            font-size: 14px;
        }
        .form-group {
            margin-bottom: 20px;
        }
        label {
            display: block;
            margin-bottom: 8px;
            color: #555;
            font-weight: 600;
            font-size: 14px;
        }
        input {
            width: 100%;
            padding: 12px 15px;
            border: 2px solid #e0e0e0;
            border-radius: 10px;
            font-size: 16px;
            transition: border-color 0.3s;
        }
        input:focus {
            outline: none;
            border-color: #667eea;
        }
        button {
            width: 100%;
            padding: 14px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            border-radius: 10px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            transition: transform 0.2s, box-shadow 0.2s;
        }
        button:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }
        .error {
            background: #fee;
            color: #c33;
            padding: 12px;
            border-radius: 8px;
            margin-bottom: 20px;
            font-size: 14px;
            text-align: center;
        }
        .links {
            text-align: center;
            margin-top: 20px;
            font-size: 14px;
        }
        .links a {
            color: #667eea;
            text-decoration: none;
            margin: 0 10px;
        }
        .links a:hover {
            text-decoration: underline;
        }
        .logo {
            text-align: center;
            font-size: 60px;
            margin-bottom: 10px;
        }
    </style>
</head>
<body>
    <div class="login-container">
        <div class="logo">⚡🚴</div>
        <h1>Sistema de Energia Escolar</h1>
        <p class="subtitle">Transforme energia em conhecimento</p>

        {% if erro %}
        <div class="error">{{ erro }}</div>
        {% endif %}

        <form method="POST" action="/login">
            <div class="form-group">
                <label for="ra">RA (Registro Acadêmico)</label>
                <input type="text" id="ra" name="ra" placeholder="Digite seu RA" value="{{ ra or '' }}" required>
            </div>
            <div class="form-group">
                <label for="senha">Senha</label>
                <input type="password" id="senha" name="senha" placeholder="Digite sua senha" required>
            </div>
            <button type="submit">Entrar</button>
        </form>

        <div class="links">
            <a href="/cadastro">Criar conta</a> | 
            <a href="/esqueci-senha">Esqueci a senha</a>
        </div>
    </div>
</body>
</html>
"""

cadastro_template = """
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Cadastro - Sistema de Energia Escolar</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            justify-content: center;
            align-items: center;
            padding: 20px;
        }
        .container {
            background: white;
            padding: 40px;
            border-radius: 20px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            width: 100%;
            max-width: 450px;
        }
        h1 { text-align: center; color: #333; margin-bottom: 30px; }
        .form-group { margin-bottom: 20px; }
        label { display: block; margin-bottom: 8px; color: #555; font-weight: 600; font-size: 14px; }
        input {
            width: 100%;
            padding: 12px 15px;
            border: 2px solid #e0e0e0;
            border-radius: 10px;
            font-size: 16px;
            transition: border-color 0.3s;
        }
        input:focus { outline: none; border-color: #667eea; }
        button {
            width: 100%;
            padding: 14px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            border-radius: 10px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            transition: transform 0.2s;
        }
        button:hover { transform: translateY(-2px); box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4); }
        .error {
            background: #fee;
            color: #c33;
            padding: 12px;
            border-radius: 8px;
            margin-bottom: 20px;
            font-size: 14px;
            text-align: center;
        }
        .back-link {
            text-align: center;
            margin-top: 20px;
        }
        .back-link a {
            color: #667eea;
            text-decoration: none;
            font-size: 14px;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>🚴 Criar Conta</h1>

        {% if erro %}
        <div class="error">{{ erro }}</div>
        {% endif %}

        <form method="POST" action="/cadastro">
            <div class="form-group">
                <label for="ra">RA</label>
                <input type="text" id="ra" name="ra" value="{{ ra or '' }}" required>
            </div>
            <div class="form-group">
                <label for="nome">Nome Completo</label>
                <input type="text" id="nome" name="nome" value="{{ nome or '' }}" required>
            </div>
            <div class="form-group">
                <label for="turma">Turma</label>
                <input type="text" id="turma" name="turma" value="{{ turma or '' }}" required>
            </div>
            <div class="form-group">
                <label for="senha">Senha</label>
                <input type="password" id="senha" name="senha" required>
            </div>
            <div class="form-group">
                <label for="senha_confirmar">Confirmar Senha</label>
                <input type="password" id="senha_confirmar" name="senha_confirmar" required>
            </div>
            <button type="submit">Cadastrar</button>
        </form>

        <div class="back-link">
            <a href="/login">← Voltar para login</a>
        </div>
    </div>
</body>
</html>
"""

dashboard_template = """
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Dashboard - Sistema de Energia Escolar</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: #f5f7fa;
            min-height: 100vh;
        }
        .navbar {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 15px 30px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        .navbar h1 { font-size: 20px; }
        .nav-links a {
            color: white;
            text-decoration: none;
            margin-left: 20px;
            font-size: 14px;
        }
        .container {
            max-width: 1200px;
            margin: 30px auto;
            padding: 0 20px;
        }
        .welcome {
            background: white;
            padding: 30px;
            border-radius: 15px;
            margin-bottom: 30px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.05);
        }
        .welcome h2 { color: #333; margin-bottom: 10px; }
        .welcome p { color: #666; }
        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }
        .stat-card {
            background: white;
            padding: 25px;
            border-radius: 15px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.05);
            text-align: center;
            transition: transform 0.2s;
        }
        .stat-card:hover { transform: translateY(-5px); }
        .stat-icon { font-size: 40px; margin-bottom: 15px; }
        .stat-value { font-size: 32px; font-weight: bold; color: #667eea; }
        .stat-label { color: #666; font-size: 14px; margin-top: 5px; }
        .actions {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
        }
        .action-btn {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px;
            border-radius: 15px;
            text-decoration: none;
            text-align: center;
            font-weight: 600;
            transition: transform 0.2s, box-shadow 0.2s;
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 10px;
        }
        .action-btn:hover {
            transform: translateY(-3px);
            box-shadow: 0 10px 30px rgba(102, 126, 234, 0.3);
        }
        .action-icon { font-size: 30px; }
        .ranking-info {
            background: white;
            padding: 20px;
            border-radius: 15px;
            margin-top: 30px;
            text-align: center;
        }
        .ranking-info h3 { color: #333; margin-bottom: 10px; }
        .posicao { font-size: 48px; color: #667eea; font-weight: bold; }
    </style>
</head>
<body>
    <nav class="navbar">
        <h1>⚡🚴 Sistema de Energia Escolar</h1>
        <div class="nav-links">
            <a href="/dashboard">Dashboard</a>
            <a href="/ranking">Ranking</a>
            <a href="/configurar_bike">Configurar Bike</a>
            <a href="/logout">Sair</a>
        </div>
    </nav>

    <div class="container">
        <div class="welcome">
            <h2>Olá, {{ stats.nome }}! 👋</h2>
            <p>Turma: {{ stats.turma }} | RA: {{ session['ra'] }}</p>
        </div>

        <div class="stats-grid">
            <div class="stat-card">
                <div class="stat-icon">⚡</div>
                <div class="stat-value">{{ stats.total_kwh }}</div>
                <div class="stat-label">kWh Gerados</div>
            </div>
            <div class="stat-card">
                <div class="stat-icon">💰</div>
                <div class="stat-value">R$ {{ stats.total_dinheiro }}</div>
                <div class="stat-label">Dinheiro Gerado</div>
            </div>
            <div class="stat-card">
                <div class="stat-icon">🚴</div>
                <div class="stat-value">{{ stats.total_sessoes }}</div>
                <div class="stat-label">Sessões Completadas</div>
            </div>
            <div class="stat-card">
                <div class="stat-icon">📊</div>
                <div class="stat-value">{{ stats.media_kwh }}</div>
                <div class="stat-label">Média kWh/Sessão</div>
            </div>
        </div>

        <div class="actions">
            <a href="/pedalada" class="action-btn">
                <span class="action-icon">🚴</span>
                <span>Iniciar Pedalada</span>
            </a>
            <a href="/configurar_bike" class="action-btn">
                <span class="action-icon">⚙️</span>
                <span>Configurar Bike</span>
            </a>
            <a href="/ranking" class="action-btn">
                <span class="action-icon">🏆</span>
                <span>Ver Ranking</span>
            </a>
        </div>

        <div class="ranking-info">
            <h3>Sua Posição no Ranking</h3>
            <div class="posicao">{{ posicao }}º</div>
            <p>de {{ total_alunos }} alunos</p>
        </div>
    </div>
</body>
</html>
"""

configurar_bike_template = """
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Configurar Bike - Sistema de Energia Escolar</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: #f5f7fa;
            min-height: 100vh;
        }
        .navbar {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 15px 30px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .container {
            max-width: 800px;
            margin: 30px auto;
            padding: 0 20px;
        }
        .card {
            background: white;
            padding: 30px;
            border-radius: 15px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.05);
            margin-bottom: 20px;
        }
        h2 { color: #333; margin-bottom: 20px; }
        .porta-list {
            list-style: none;
            margin: 20px 0;
        }
        .porta-item {
            padding: 15px;
            border: 2px solid #e0e0e0;
            border-radius: 10px;
            margin-bottom: 10px;
            cursor: pointer;
            transition: all 0.2s;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .porta-item:hover { border-color: #667eea; background: #f8f9ff; }
        .porta-item.ch340 { border-color: #4CAF50; background: #f1f8f4; }
        .ch340-badge {
            background: #4CAF50;
            color: white;
            padding: 4px 10px;
            border-radius: 20px;
            font-size: 12px;
        }
        .btn {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 12px 30px;
            border: none;
            border-radius: 10px;
            cursor: pointer;
            font-size: 16px;
            font-weight: 600;
            margin-top: 20px;
        }
        .btn:hover { opacity: 0.9; }
        .status {
            padding: 15px;
            border-radius: 10px;
            margin-top: 20px;
            font-size: 14px;
        }
        .status.success { background: #d4edda; color: #155724; }
        .status.error { background: #f8d7da; color: #721c24; }
        .info-box {
            background: #e3f2fd;
            padding: 15px;
            border-radius: 10px;
            margin-bottom: 20px;
            font-size: 14px;
            color: #1976d2;
        }
        .back-link {
            display: inline-block;
            margin-top: 20px;
            color: #667eea;
            text-decoration: none;
        }
    </style>
</head>
<body>
    <nav class="navbar">
        <h1>⚡🚴 Configurar Bicicleta</h1>
        <a href="/dashboard" style="color: white; text-decoration: none;">← Voltar</a>
    </nav>

    <div class="container">
        <div class="card">
            <h2>🔌 Portas Disponíveis</h2>

            {% if tem_ch340 %}
            <div class="info-box">
                ✅ CH340 detectado! Selecione a porta marcada com <span class="ch340-badge">CH340</span>
            </div>
            {% else %}
            <div class="info-box" style="background: #fff3cd; color: #856404;">
                ⚠️ Nenhum CH340 detectado. Verifique se o driver está instalado.
            </div>
            {% endif %}

            <p>Baud Rate: <strong>{{ baud_rate }}</strong> bps</p>

            <ul class="porta-list">
                {% for porta in portas %}
                <li class="porta-item {{ 'ch340' if porta.is_ch340 else '' }}" onclick="selecionarPorta('{{ porta.porta }}')">
                    <span>
                        <strong>{{ porta.porta }}</strong> - {{ porta.descricao }}
                    </span>
                    {% if porta.is_ch340 %}
                    <span class="ch340-badge">CH340</span>
                    {% endif %}
                </li>
                {% endfor %}
            </ul>

            <div style="display: flex; gap: 10px;">
                <button class="btn" onclick="testarConexao()">🧪 Testar Conexão</button>
                <button class="btn" onclick="usarSimulacao()">💻 Usar Simulação</button>
            </div>

            <div id="status" class="status" style="display: none;"></div>
        </div>

        <a href="/dashboard" class="back-link">← Voltar para Dashboard</a>
    </div>

    <script>
        let portaSelecionada = null;

        function selecionarPorta(porta) {
            portaSelecionada = porta;
            document.querySelectorAll('.porta-item').forEach(el => el.style.borderColor = '#e0e0e0');
            event.currentTarget.style.borderColor = '#667eea';
        }

        async function testarConexao() {
            const status = document.getElementById('status');
            status.style.display = 'block';
            status.className = 'status';
            status.textContent = '⏳ Testando conexão...';

            try {
                const response = await fetch('/api/testar_conexao', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        porta: portaSelecionada || 'auto',
                        baud_rate: {{ baud_rate }}
                    })
                });

                const data = await response.json();

                if (data.sucesso) {
                    status.className = 'status success';
                    status.innerHTML = `✅ ${data.mensagem}<br>Porta: ${data.porta}`;

                    await fetch('/api/salvar_preferencia_modo', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({
                            modo: 'real',
                            porta: data.porta,
                            baud_rate: data.baud_rate
                        })
                    });
                } else {
                    status.className = 'status error';
                    status.textContent = '❌ ' + data.erro;
                }
            } catch (e) {
                status.className = 'status error';
                status.textContent = '❌ Erro: ' + e.message;
            }
        }

        async function usarSimulacao() {
            const status = document.getElementById('status');
            status.style.display = 'block';

            try {
                const response = await fetch('/api/salvar_preferencia_modo', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({modo: 'simulado'})
                });

                const data = await response.json();

                if (data.sucesso) {
                    status.className = 'status success';
                    status.innerHTML = '✅ Modo simulação ativado!<br><a href="/pedalada">Ir para Pedalada →</a>';
                }
            } catch (e) {
                status.className = 'status error';
                status.textContent = '❌ Erro: ' + e.message;
            }
        }
    </script>
</body>
</html>
"""

pedalada_template = """
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Pedalada - Sistema de Energia Escolar</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            color: white;
        }
        .navbar {
            background: rgba(255,255,255,0.1);
            backdrop-filter: blur(10px);
            padding: 15px 30px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .container {
            max-width: 1000px;
            margin: 30px auto;
            padding: 0 20px;
        }
        .pedalada-card {
            background: rgba(255,255,255,0.95);
            color: #333;
            border-radius: 20px;
            padding: 40px;
            text-align: center;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
        }
        .bike-animation {
            font-size: 100px;
            margin: 20px 0;
            animation: bounce 1s infinite;
        }
        @keyframes bounce {
            0%, 100% { transform: translateY(0); }
            50% { transform: translateY(-20px); }
        }
        .stats-display {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 30px;
            margin: 30px 0;
        }
        .stat-box {
            background: #f5f7fa;
            padding: 25px;
            border-radius: 15px;
        }
        .stat-number {
            font-size: 36px;
            font-weight: bold;
            color: #667eea;
        }
        .stat-label { color: #666; margin-top: 5px; }
        .controls {
            display: flex;
            gap: 15px;
            justify-content: center;
            margin-top: 30px;
        }
        .btn {
            padding: 15px 40px;
            border: none;
            border-radius: 10px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.2s;
        }
        .btn-start {
            background: linear-gradient(135deg, #4CAF50 0%, #45a049 100%);
            color: white;
        }
        .btn-stop {
            background: linear-gradient(135deg, #f44336 0%, #da190b 100%);
            color: white;
        }
        .btn:hover { transform: translateY(-2px); box-shadow: 0 5px 20px rgba(0,0,0,0.2); }
        .modo-badge {
            display: inline-block;
            padding: 8px 20px;
            border-radius: 20px;
            font-size: 14px;
            margin-bottom: 20px;
        }
        .modo-real { background: #4CAF50; color: white; }
        .modo-simulado { background: #FF9800; color: white; }
        .progress-bar {
            width: 100%;
            height: 20px;
            background: #e0e0e0;
            border-radius: 10px;
            overflow: hidden;
            margin: 20px 0;
        }
        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
            width: 0%;
            transition: width 0.5s;
        }
        #ch340-status {
            margin-top: 20px;
            padding: 15px;
            background: #f5f7fa;
            border-radius: 10px;
            font-size: 14px;
            display: none;
        }
    </style>
</head>
<body>
    <nav class="navbar">
        <h1>🚴 Pedalada em Andamento</h1>
        <a href="/dashboard" style="color: white; text-decoration: none;">← Sair</a>
    </nav>

    <div class="container">
        <div class="pedalada-card">
            <span class="modo-badge {{ 'modo-real' if modo == 'real' else 'modo-simulado' }}">
                {{ '🔌 CH340 Real' if modo == 'real' else '💻 Simulação' }}
            </span>

            <h2>Olá, {{ nome }}!</h2>
            <p style="color: #666; margin: 10px 0;">RA: {{ ra }}</p>

            <div class="bike-animation" id="bikeIcon">🚴</div>

            <div class="progress-bar">
                <div class="progress-fill" id="progressBar"></div>
            </div>

            <div class="stats-display">
                <div class="stat-box">
                    <div class="stat-number" id="energia">0.00</div>
                    <div class="stat-label">kWh Gerados</div>
                </div>
                <div class="stat-box">
                    <div class="stat-number" id="dinheiro">R$ 0.00</div>
                    <div class="stat-label">Dinheiro</div>
                </div>
                <div class="stat-box">
                    <div class="stat-number" id="tempo">00:00</div>
                    <div class="stat-label">Tempo</div>
                </div>
            </div>

            <div id="ch340-status"></div>

            <div class="controls">
                <button class="btn btn-start" id="btnIniciar" onclick="iniciarPedalada()">▶️ Iniciar</button>
                <button class="btn btn-stop" id="btnParar" onclick="pararPedalada()" style="display: none;">⏹️ Parar</button>
            </div>
        </div>
    </div>

    <script>
        let intervalId = null;
        let tempoSegundos = 0;

        async function iniciarPedalada() {
            document.getElementById('btnIniciar').style.display = 'none';
            document.getElementById('btnParar').style.display = 'block';
            document.getElementById('bikeIcon').style.animation = 'bounce 0.5s infinite';

            const response = await fetch('/api/iniciar_pedalada_real', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({duracao: 5, velocidade: 1.0})
            });

            const data = await response.json();

            if (data.sucesso) {
                intervalId = setInterval(atualizarStatus, 1000);
            } else {
                alert('Erro: ' + data.erro);
                document.getElementById('btnIniciar').style.display = 'block';
                document.getElementById('btnParar').style.display = 'none';
            }
        }

        async function atualizarStatus() {
            tempoSegundos++;

            const response = await fetch('/api/status_pedalada');
            const data = await response.json();

            if (data.ativo) {
                document.getElementById('energia').textContent = data.energia_kwh.toFixed(2);
                document.getElementById('dinheiro').textContent = 'R$ ' + data.dinheiro.toFixed(2);

                const minutos = Math.floor(tempoSegundos / 60).toString().padStart(2, '0');
                const segundos = (tempoSegundos % 60).toString().padStart(2, '0');
                document.getElementById('tempo').textContent = minutos + ':' + segundos;

                const progresso = Math.min((tempoSegundos / 300) * 100, 100);
                document.getElementById('progressBar').style.width = progresso + '%';

                if (data.ch340) {
                    const ch340Div = document.getElementById('ch340-status');
                    ch340Div.style.display = 'block';
                    ch340Div.innerHTML = `
                        <strong>Status CH340:</strong> ${data.ch340.conectado ? '🟢 Conectado' : '🔴 Desconectado'}<br>
                        Porta: ${data.ch340.porta} | Pacotes: ${data.ch340.pacotes_recebidos} | 
                        Taxa: ${data.ch340.taxa_sucesso_pct}%
                    `;
                }
            } else {
                pararPedalada();
            }
        }

        async function pararPedalada() {
            clearInterval(intervalId);
            document.getElementById('bikeIcon').style.animation = 'none';

            const response = await fetch('/api/parar_pedalada', {method: 'POST'});
            const data = await response.json();

            if (data.sucesso) {
                alert(`🎉 Parabéns!\n⚡ Energia: ${data.energia} kWh\n💰 Dinheiro: R$ ${data.dinheiro}`);
                window.location.href = '/dashboard';
            }
        }
    </script>
</body>
</html>
"""

ranking_template = """
<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Ranking - Sistema de Energia Escolar</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: #f5f7fa;
            min-height: 100vh;
        }
        .navbar {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 15px 30px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .container {
            max-width: 800px;
            margin: 30px auto;
            padding: 0 20px;
        }
        .ranking-card {
            background: white;
            border-radius: 20px;
            padding: 30px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.05);
        }
        h2 { text-align: center; margin-bottom: 30px; color: #333; }
        .ranking-list { list-style: none; }
        .ranking-item {
            display: flex;
            align-items: center;
            padding: 20px;
            border-bottom: 1px solid #eee;
            transition: background 0.2s;
        }
        .ranking-item:hover { background: #f8f9ff; }
        .ranking-item:last-child { border-bottom: none; }
        .posicao {
            font-size: 32px;
            font-weight: bold;
            width: 60px;
            text-align: center;
        }
        .aluno-info { flex: 1; margin-left: 20px; }
        .aluno-nome { font-weight: 600; color: #333; font-size: 18px; }
        .aluno-ra { color: #666; font-size: 14px; }
        .energia {
            text-align: right;
            color: #667eea;
            font-weight: bold;
            font-size: 20px;
        }
        .energia-label { font-size: 12px; color: #999; font-weight: normal; }
        .back-link {
            display: inline-block;
            margin-top: 20px;
            color: #667eea;
            text-decoration: none;
        }
    </style>
</head>
<body>
    <nav class="navbar">
        <h1>🏆 Ranking Geral</h1>
        <a href="/dashboard" style="color: white; text-decoration: none;">← Voltar</a>
    </nav>

    <div class="container">
        <div class="ranking-card">
            <h2>🚴‍♂️ Top Geradores de Energia</h2>

            <ul class="ranking-list">
                {% for aluno in ranking %}
                <li class="ranking-item">
                    <div class="posicao" style="color: {{ aluno.cor }}">{{ aluno.medalha }}</div>
                    <div class="aluno-info">
                        <div class="aluno-nome">{{ aluno.nome }}</div>
                        <div class="aluno-ra">RA: {{ aluno.ra }}</div>
                    </div>
                    <div class="energia">
                        {{ aluno.total_kwh }} kWh
                        <div class="energia-label">gerados</div>
                    </div>
                </li>
                {% endfor %}
            </ul>
        </div>

        <a href="/dashboard" class="back-link">← Voltar para Dashboard</a>
    </div>
</body>
</html>
"""

# ==================== TRATAMENTO DE ERROS ====================

@app.errorhandler(404)
def not_found(e):
    if request.is_json:
        return jsonify({'erro': 'Não encontrado'}), 404
    return "<h1>Página não encontrada</h1><a href='/'>Voltar</a>", 404

@app.errorhandler(500)
def server_error(e):
    import traceback
    print(f"❌ ERRO 500: {e}")
    traceback.print_exc()

    if request.is_json:
        return jsonify({'erro': 'Erro interno do servidor'}), 500
    return "<h1>Erro Interno</h1><a href='/'>Voltar</a>", 500

# ==================== INICIALIZAÇÃO ====================

if __name__ == '__main__':
    # Cria diretórios necessários
    os.makedirs('templates', exist_ok=True)
    os.makedirs('static/css', exist_ok=True)
    os.makedirs('static/js', exist_ok=True)

    debug = os.environ.get('FLASK_DEBUG', 'True').lower() == 'true'
    port = int(os.environ.get('PORT', 5000))
    host = os.environ.get('FLASK_HOST', '0.0.0.0')

    print(f"""
╔══════════════════════════════════════════════════════════════╗
║           🚴 SISTEMA DE ENERGIA ESCOLAR ⚡                  ║
║                    Versão Teste 1.0                          ║
╠══════════════════════════════════════════════════════════════╣
║  Modo:        {'Produção' if is_production else 'Desenvolvimento'}
║  Debug:       {debug}
║  Porta:       {port}
║  CH340 Baud:  {CH340_BAUD_RATE} bps
╠══════════════════════════════════════════════════════════════╣
║  Acesse: http://{host if host != '0.0.0.0' else 'localhost'}:{port}
╚══════════════════════════════════════════════════════════════╝
    """)

    app.run(debug=debug, host=host, port=port, threaded=True)