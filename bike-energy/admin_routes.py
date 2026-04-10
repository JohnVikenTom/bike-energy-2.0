"""
admin_routes.py - Rotas administrativas do sistema
"""

import functools
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify

from database import db
from models import hash_senha, Administrador
from business import EstatisticasService

# Blueprint para rotas admin
admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

stats_service = EstatisticasService(db)


def admin_required(f):
    """Decorador que exige login de administrador."""
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        if 'admin_username' not in session:
            return redirect(url_for('admin.login'))
        return f(*args, **kwargs)
    return decorated_function


@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Tela de login do administrador."""
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        senha = request.form.get('senha', '')
        
        if not username or not senha:
            return render_template('admin/login_admin.html', erro="Preencha todos os campos!")
        
        senha_hash = hash_senha(senha)
        admin = db.autenticar_admin(username, senha_hash)
        
        if admin:
            session['admin_username'] = admin['username']
            session['admin_nome'] = admin['nome']
            session['admin_nivel'] = admin['nivel']
            flash(f"Bem-vindo, {admin['nome']}!")
            return redirect(url_for('admin.dashboard'))
        else:
            return render_template('admin/login_admin.html', 
                                 erro="Usuário ou senha incorretos!")
    
    return render_template('admin/login_admin.html')


@admin_bp.route('/logout')
def logout():
    """Logout do admin."""
    session.pop('admin_username', None)
    session.pop('admin_nome', None)
    session.pop('admin_nivel', None)
    flash("Logout realizado com sucesso!")
    return redirect(url_for('admin.login'))


@admin_bp.route('/')
@admin_required
def dashboard():
    """Painel principal do administrador."""
    stats = db.obter_estatisticas_admin()
    return render_template('admin/dashboard.html', stats=stats)


@admin_bp.route('/alunos')
@admin_required
def gerenciar_alunos():
    """Lista e gerencia alunos."""
    filtro = request.args.get('filtro', '')
    turma = request.args.get('turma', '')
    ordenar = request.args.get('ordenar', 'nome')
    
    alunos = db.listar_alunos_admin(filtro=filtro, turma=turma, ordenar_por=ordenar)
    
    # Lista de turmas para filtro
    turmas = db.listar_alunos()
    turmas_unicas = sorted(set(a['turma'] for a in turmas if a.get('turma')))
    
    return render_template('admin/alunos.html', 
                         alunos=alunos, 
                         turmas=turmas_unicas,
                         filtro=filtro,
                         turma_selecionada=turma)


@admin_bp.route('/aluno/<int:aluno_id>/resetar-senha', methods=['POST'])
@admin_required
def resetar_senha_aluno(aluno_id):
    """Reseta senha de aluno para padrão."""
    nova_senha = request.form.get('nova_senha', '123456')
    
    if len(nova_senha) < 4:
        flash("Senha deve ter pelo menos 4 caracteres!", 'erro')
        return redirect(url_for('admin.gerenciar_alunos'))
    
    senha_hash = hash_senha(nova_senha)
    
    if db.resetar_senha_aluno(aluno_id, senha_hash):
        flash(f"Senha resetada com sucesso! Nova senha: {nova_senha}", 'sucesso')
    else:
        flash("Erro ao resetar senha!", 'erro')
    
    return redirect(url_for('admin.gerenciar_alunos'))


@admin_bp.route('/aluno/<int:aluno_id>/excluir', methods=['POST'])
@admin_required
def excluir_aluno(aluno_id):
    """Exclui aluno do sistema."""
    # TODO: Adicionar confirmação extra para super admin
    
    if db.excluir_aluno(aluno_id):
        flash("Aluno excluído com sucesso!", 'sucesso')
    else:
        flash("Erro ao excluir aluno!", 'erro')
    
    return redirect(url_for('admin.gerenciar_alunos'))


@admin_bp.route('/estatisticas')
@admin_required
def estatisticas_detalhadas():
    """Estatísticas avançadas para admin."""
    # Dados para gráficos
    stats = db.obter_estatisticas_admin()
    
    return render_template('admin/estatisticas.html', stats=stats)


@admin_bp.route('/api/dados-grafico')
@admin_required
def api_dados_grafico():
    """API para dados de gráficos (AJAX)."""
    tipo = request.args.get('tipo', 'energia_por_dia')
    
    conn = db._get_connection()
    cursor = conn.cursor()
    
    if tipo == 'energia_por_dia':
        cursor.execute("""
            SELECT date(data_hora) as dia, SUM(energia_kwh) as total
            FROM sessoes
            WHERE data_hora >= date('now', '-30 days')
            GROUP BY dia
            ORDER BY dia
        """)
        dados = [{'x': row['dia'], 'y': row['total']} for row in cursor.fetchall()]
    
    elif tipo == 'top_alunos':
        cursor.execute("""
            SELECT a.nome, SUM(s.energia_kwh) as total
            FROM alunos a
            JOIN sessoes s ON a.id = s.aluno_id
            GROUP BY a.id
            ORDER BY total DESC
            LIMIT 10
        """)
        dados = [{'nome': row['nome'], 'energia': row['total']} for row in cursor.fetchall()]
    
    elif tipo == 'potencia_por_turma':
        cursor.execute("""
            SELECT a.turma, AVG(s.potencia_media) as media
            FROM alunos a
            JOIN sessoes s ON a.id = s.aluno_id
            GROUP BY a.turma
        """)
        dados = [{'turma': row['turma'], 'potencia': row['media']} for row in cursor.fetchall()]
    
    else:
        dados = []
    
    return jsonify(dados)