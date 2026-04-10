
# Arquivo 2: database.py - Camada de persistência corrigida

database_py = '''"""
database.py - Camada de persistência usando SQLite
CORREÇÕES: Thread-safety completa, WAL mode, foreign keys, 
           tratamento de erros robusto, connection pooling por thread
"""

import sqlite3
import threading
import hashlib
import os
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from models import gerar_token_recuperacao, hash_senha


class DatabaseManager:
    """
    Gerenciador do banco de dados SQLite.
    Implementa padrão Singleton thread-safe com connection pooling.
    """
    
    _instance = None
    _lock = threading.Lock()
    _local = threading.local()
    
    def __new__(cls, db_path: str = "energia_escola.db"):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def __init__(self, db_path: str = "energia_escola.db"):
        if self._initialized:
            return
            
        self.db_path = db_path
        self._init_database()
        self._initialized = True
    
    def _get_connection(self) -> sqlite3.Connection:
        """Cria conexão thread-safe com WAL mode."""
        if not hasattr(self._local, 'connection') or self._local.connection is None:
            self._local.connection = sqlite3.connect(
                self.db_path,
                check_same_thread=False,
                timeout=20.0,
                isolation_level=None
            )
            self._local.connection.row_factory = sqlite3.Row
            # Configurações de performance e segurança
            self._local.connection.execute("PRAGMA journal_mode=WAL")
            self._local.connection.execute("PRAGMA busy_timeout=20000")
            self._local.connection.execute("PRAGMA foreign_keys=ON")
            self._local.connection.execute("PRAGMA synchronous=NORMAL")
        
        return self._local.connection
    
    def _close_connection(self):
        """Fecha conexão da thread atual."""
        if hasattr(self._local, 'connection') and self._local.connection:
            try:
                self._local.connection.close()
            except:
                pass
            self._local.connection = None
    
    def _init_database(self):
        """Inicializa as tabelas do banco de dados."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Tabela de alunos
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS alunos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ra_base TEXT NOT NULL,
                ra_digito TEXT NOT NULL,
                ra_estado TEXT NOT NULL,
                nome TEXT NOT NULL,
                turma TEXT NOT NULL,
                senha_hash TEXT NOT NULL,
                data_cadastro TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(ra_base, ra_digito, ra_estado)
            )
        """)
        
        # Tabela de sessões
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                aluno_id INTEGER NOT NULL,
                energia_kwh REAL NOT NULL,
                duracao_minutos INTEGER,
                data_hora TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                dinheiro_gerado REAL NOT NULL,
                potencia_maxima REAL DEFAULT 0,
                potencia_media REAL DEFAULT 0,
                rpm_maximo INTEGER DEFAULT 0,
                rpm_medio REAL DEFAULT 0,
                tensao_media REAL DEFAULT 0,
                corrente_media REAL DEFAULT 0,
                eficiencia REAL DEFAULT 0,
                FOREIGN KEY (aluno_id) REFERENCES alunos(id) ON DELETE CASCADE
            )
        """)
        
        # Tabela de tokens de recuperação
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tokens_recuperacao (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                aluno_id INTEGER NOT NULL,
                token TEXT NOT NULL UNIQUE,
                criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expira_em TIMESTAMP NOT NULL,
                usado INTEGER DEFAULT 0,
                FOREIGN KEY (aluno_id) REFERENCES alunos(id) ON DELETE CASCADE
            )
        """)
        
        # Tabela de administradores
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS administradores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                senha_hash TEXT NOT NULL,
                nome TEXT NOT NULL,
                nivel TEXT DEFAULT 'padrao',
                ultimo_login TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Inserir admin padrão se não existir
        senha_admin_padrao = hash_senha("admin123")
        cursor.execute("""
            INSERT OR IGNORE INTO administradores (username, senha_hash, nome, nivel)
            VALUES (?, ?, ?, ?)
        """, ("admin", senha_admin_padrao, "Administrador Principal", "super"))
        
        # Tabela de dados técnicos detalhados
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS dados_tecnicos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sessao_id INTEGER NOT NULL,
                tempo_segundo INTEGER NOT NULL,
                potencia_watts REAL,
                rpm INTEGER,
                tensao_volts REAL,
                corrente_amperes REAL,
                FOREIGN KEY (sessao_id) REFERENCES sessoes(id) ON DELETE CASCADE
            )
        """)
        
        # Índices para performance
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_alunos_ra ON alunos(ra_base, ra_digito, ra_estado)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessoes_aluno ON sessoes(aluno_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessoes_data ON sessoes(data_hora)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessoes_energia ON sessoes(energia_kwh DESC)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_tokens_token ON tokens_recuperacao(token)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_tokens_aluno ON tokens_recuperacao(aluno_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_dados_tecnicos_sessao ON dados_tecnicos(sessao_id)")
        
        conn.commit()
    
    # ==================== OPERAÇÕES DE ALUNOS ====================
    
    def _get_aluno_id(self, ra_base: str, ra_digito: str, ra_estado: str) -> Optional[int]:
        """Busca o ID interno do aluno pelos componentes do RA."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM alunos WHERE ra_base = ? AND ra_digito = ? AND ra_estado = ?",
            (ra_base.upper(), ra_digito.upper(), ra_estado.upper())
        )
        row = cursor.fetchone()
        return row['id'] if row else None
    
    def cadastrar_aluno(self, ra_base: str, ra_digito: str, ra_estado: str, 
                        nome: str, turma: str, senha_hash: str) -> bool:
        """Cadastra um novo aluno no sistema."""
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                """INSERT INTO alunos (ra_base, ra_digito, ra_estado, nome, turma, senha_hash) 
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (ra_base.upper(), ra_digito.upper(), ra_estado.upper(), 
                 nome, turma.upper(), senha_hash)
            )
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False
        except Exception as e:
            print(f"Erro ao cadastrar aluno: {e}")
            return False
    
    def autenticar_aluno(self, ra_base: str, ra_digito: str, ra_estado: str, 
                         senha_hash: str) -> Optional[Dict[str, Any]]:
        """Autentica aluno verificando RA completo e senha."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """SELECT id, ra_base, ra_digito, ra_estado, nome, turma, data_cadastro 
               FROM alunos 
               WHERE ra_base = ? AND ra_digito = ? AND ra_estado = ? AND senha_hash = ?""",
            (ra_base.upper(), ra_digito.upper(), ra_estado.upper(), senha_hash)
        )
        row = cursor.fetchone()
        
        if row:
            dados = dict(row)
            dados['ra'] = f"{dados['ra_base']}-{dados['ra_digito']}/{dados['ra_estado']}"
            return dados
        return None
    
    def buscar_aluno(self, ra_base: str, ra_digito: str = None, ra_estado: str = None) -> Optional[Dict[str, Any]]:
        """Busca um aluno pelo RA."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        if ra_digito and ra_estado:
            cursor.execute(
                """SELECT id, ra_base, ra_digito, ra_estado, nome, turma, data_cadastro 
                   FROM alunos 
                   WHERE ra_base = ? AND ra_digito = ? AND ra_estado = ?""",
                (ra_base.upper(), ra_digito.upper(), ra_estado.upper())
            )
        else:
            cursor.execute(
                """SELECT id, ra_base, ra_digito, ra_estado, nome, turma, data_cadastro 
                   FROM alunos 
                   WHERE ra_base = ?""",
                (ra_base.upper(),)
            )
        
        row = cursor.fetchone()
        
        if row:
            dados = dict(row)
            dados['ra'] = f"{dados['ra_base']}-{dados['ra_digito']}/{dados['ra_estado']}"
            return dados
        return None
    
    def buscar_aluno_por_ra_completo(self, ra_completo: str) -> Optional[Dict[str, Any]]:
        """Busca aluno pelo RA no formato BASE-DIGITO/ESTADO."""
        try:
            base_digito, estado = ra_completo.split('/')
            ra_base, ra_digito = base_digito.split('-')
            return self.buscar_aluno(ra_base, ra_digito, estado)
        except ValueError:
            return None
    
    def verificar_senha(self, ra_base: str, ra_digito: str, ra_estado: str, 
                       senha_hash: str) -> bool:
        """Verifica se a senha está correta para o RA."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """SELECT 1 FROM alunos 
               WHERE ra_base = ? AND ra_digito = ? AND ra_estado = ? AND senha_hash = ?""",
            (ra_base.upper(), ra_digito.upper(), ra_estado.upper(), senha_hash)
        )
        row = cursor.fetchone()
        return row is not None
    
    def alterar_senha(self, ra_base: str, ra_digito: str, ra_estado: str, 
                      nova_senha_hash: str) -> bool:
        """Altera a senha de um aluno."""
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                """UPDATE alunos SET senha_hash = ? 
                   WHERE ra_base = ? AND ra_digito = ? AND ra_estado = ?""",
                (nova_senha_hash, ra_base.upper(), ra_digito.upper(), ra_estado.upper())
            )
            conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            print(f"Erro ao alterar senha: {e}")
            return False
    
    def listar_alunos(self, turma: Optional[str] = None) -> List[Dict[str, Any]]:
        """Lista todos os alunos, opcionalmente filtrados por turma."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        if turma:
            cursor.execute(
                """SELECT id, ra_base, ra_digito, ra_estado, nome, turma 
                   FROM alunos WHERE turma = ? ORDER BY nome""",
                (turma.upper(),)
            )
        else:
            cursor.execute("""SELECT id, ra_base, ra_digito, ra_estado, nome, turma 
                            FROM alunos ORDER BY nome""")
            
        rows = cursor.fetchall()
        resultado = []
        for row in rows:
            dados = dict(row)
            dados['ra'] = f"{dados['ra_base']}-{dados['ra_digito']}/{dados['ra_estado']}"
            resultado.append(dados)
        return resultado
    
    # ==================== OPERAÇÕES DE TOKENS ====================
    
    def criar_token_recuperacao(self, ra_completo: str, minutos_validade: int = 30) -> Optional[str]:
        """Cria um novo token de recuperação de senha."""
        try:
            base_digito, estado = ra_completo.split('/')
            ra_base, ra_digito = base_digito.split('-')
        except ValueError:
            return None
        
        aluno = self.buscar_aluno(ra_base, ra_digito, estado)
        if not aluno:
            return None
        
        aluno_id = aluno['id']
        token = gerar_token_recuperacao()
        expira_em = datetime.now() + timedelta(minutes=minutos_validade)
        
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            
            # Invalidar tokens antigos
            cursor.execute(
                "UPDATE tokens_recuperacao SET usado = 1 WHERE aluno_id = ? AND usado = 0",
                (aluno_id,)
            )
            
            cursor.execute(
                "INSERT INTO tokens_recuperacao (aluno_id, token, expira_em) VALUES (?, ?, ?)",
                (aluno_id, token, expira_em.isoformat())
            )
            conn.commit()
            return token
        except Exception as e:
            print(f"Erro ao criar token: {e}")
            return None
    
    def validar_token_recuperacao(self, token: str) -> Optional[str]:
        """Valida um token de recuperação. Retorna o RA se válido."""
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            
            cursor.execute(
                """SELECT t.aluno_id, t.expira_em, t.usado,
                          a.ra_base, a.ra_digito, a.ra_estado
                   FROM tokens_recuperacao t
                   JOIN alunos a ON t.aluno_id = a.id
                   WHERE t.token = ?""",
                (token,)
            )
            row = cursor.fetchone()
            
            if not row:
                return None
            
            expira_em = datetime.fromisoformat(row['expira_em'])
            usado = bool(row['usado'])
            
            if usado or datetime.now() > expira_em:
                return None
            
            ra = f"{row['ra_base']}-{row['ra_digito']}/{row['ra_estado']}"
            return ra
        except Exception as e:
            print(f"Erro ao validar token: {e}")
            return None
    
    def marcar_token_usado(self, token: str) -> bool:
        """Marca um token como usado."""
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE tokens_recuperacao SET usado = 1 WHERE token = ?",
                (token,)
            )
            conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            print(f"Erro ao marcar token: {e}")
            return False
    
    # ==================== OPERAÇÕES DE SESSÕES ====================
    
    def registrar_sessao(self, ra_completo: str, energia_kwh: float, 
                        duracao_minutos: int, dinheiro_gerado: float,
                        dados_tecnicos: Optional[Dict] = None) -> Optional[int]:
        """Registra uma nova sessão de geração de energia."""
        try:
            base_digito, estado = ra_completo.split('/')
            ra_base, ra_digito = base_digito.split('-')
        except ValueError:
            return None
        
        aluno_id = self._get_aluno_id(ra_base, ra_digito, estado)
        if not aluno_id:
            return None
        
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            
            # Extrair dados técnicos
            pot_max = dados_tecnicos.get('potencia_maxima', 0) if dados_tecnicos else 0
            pot_med = dados_tecnicos.get('potencia_media', 0) if dados_tecnicos else 0
            rpm_max = dados_tecnicos.get('rpm_maximo', 0) if dados_tecnicos else 0
            rpm_med = dados_tecnicos.get('rpm_medio', 0) if dados_tecnicos else 0
            tens_med = dados_tecnicos.get('tensao_media', 0) if dados_tecnicos else 0
            corr_med = dados_tecnicos.get('corrente_media', 0) if dados_tecnicos else 0
            efic = dados_tecnicos.get('eficiencia', 0) if dados_tecnicos else 0
            
            cursor.execute("""
                INSERT INTO sessoes (
                    aluno_id, energia_kwh, duracao_minutos, dinheiro_gerado,
                    potencia_maxima, potencia_media, rpm_maximo, rpm_medio,
                    tensao_media, corrente_media, eficiencia
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (aluno_id, energia_kwh, duracao_minutos, dinheiro_gerado,
                  pot_max, pot_med, rpm_max, rpm_med, tens_med, corr_med, efic))
            
            sessao_id = cursor.lastrowid
            
            # Salvar dados técnicos detalhados
            if dados_tecnicos and 'serie_temporal' in dados_tecnicos:
                serie = dados_tecnicos['serie_temporal']
                for ponto in serie:
                    cursor.execute("""
                        INSERT INTO dados_tecnicos (
                            sessao_id, tempo_segundo, potencia_watts, rpm,
                            tensao_volts, corrente_amperes
                        ) VALUES (?, ?, ?, ?, ?, ?)
                    """, (sessao_id, ponto.get('tempo', 0), ponto.get('potencia', 0),
                          ponto.get('rpm', 0), ponto.get('tensao', 0), ponto.get('corrente', 0)))
            
            conn.commit()
            return sessao_id
        except Exception as e:
            print(f"Erro ao registrar sessão: {e}")
            return None
    
    def obter_sessoes_aluno(self, ra_completo: str) -> List[Dict[str, Any]]:
        """Obtém todas as sessões de um aluno específico."""
        try:
            base_digito, estado = ra_completo.split('/')
            ra_base, ra_digito = base_digito.split('-')
        except ValueError:
            return []
        
        aluno_id = self._get_aluno_id(ra_base, ra_digito, estado)
        if not aluno_id:
            return []
        
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, energia_kwh, duracao_minutos, data_hora, dinheiro_gerado,
                   potencia_maxima, potencia_media, rpm_maximo, rpm_medio,
                   tensao_media, corrente_media, eficiencia
            FROM sessoes WHERE aluno_id = ? ORDER BY data_hora DESC
        """, (aluno_id,))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    
    def obter_estatisticas_aluno(self, ra_completo: str) -> Optional[Dict[str, Any]]:
        """Calcula estatísticas agregadas de um aluno."""
        try:
            base_digito, estado = ra_completo.split('/')
            ra_base, ra_digito = base_digito.split('-')
        except ValueError:
            return None
        
        aluno_id = self._get_aluno_id(ra_base, ra_digito, estado)
        if not aluno_id:
            return None
        
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 
                COALESCE(SUM(energia_kwh), 0) as total_kwh,
                COALESCE(AVG(energia_kwh), 0) as media_kwh,
                COALESCE(MAX(energia_kwh), 0) as max_kwh,
                COUNT(*) as total_sessoes,
                COALESCE(SUM(dinheiro_gerado), 0) as total_dinheiro,
                COALESCE(MAX(potencia_maxima), 0) as potencia_maxima,
                COALESCE(MAX(rpm_maximo), 0) as rpm_maximo,
                COALESCE(AVG(eficiencia), 0) as eficiencia_media
            FROM sessoes WHERE aluno_id = ?
        """, (aluno_id,))
        row = cursor.fetchone()
        
        if row:
            return dict(row)
        return None
    
    def obter_ranking(self, limite: int = 10) -> List[Dict[str, Any]]:
        """Retorna ranking dos alunos por energia total gerada."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 
                a.ra_base || '-' || a.ra_digito || '/' || a.ra_estado as ra,
                a.nome,
                a.turma,
                COALESCE(SUM(s.energia_kwh), 0) as total_kwh,
                COALESCE(SUM(s.dinheiro_gerado), 0) as total_dinheiro,
                COUNT(s.id) as total_sessoes
            FROM alunos a
            LEFT JOIN sessoes s ON a.id = s.aluno_id
            GROUP BY a.id, a.nome, a.turma
            HAVING total_kwh > 0
            ORDER BY total_kwh DESC
            LIMIT ?
        """, (limite,))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    
    def obter_estatisticas_gerais(self) -> Dict[str, Any]:
        """Retorna estatísticas gerais de toda a turma/escola."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT 
                COALESCE(SUM(energia_kwh), 0) as total_geral_kwh,
                COALESCE(AVG(energia_kwh), 0) as media_geral_kwh,
                COALESCE(MAX(energia_kwh), 0) as max_geral_kwh,
                COUNT(DISTINCT aluno_id) as total_alunos_ativos,
                COUNT(*) as total_sessoes
            FROM sessoes
        """)
        stats = dict(cursor.fetchone())
        
        cursor.execute("""
            SELECT a.nome, a.ra_base || '-' || a.ra_digito || '/' || a.ra_estado as ra, 
                   SUM(s.energia_kwh) as total
            FROM alunos a
            JOIN sessoes s ON a.id = s.aluno_id
            GROUP BY a.id, a.nome
            ORDER BY total DESC
            LIMIT 1
        """)
        top = cursor.fetchone()
        
        return {
            **stats,
            'top_aluno_nome': top['nome'] if top else 'N/A',
            'top_aluno_ra': top['ra'] if top else 'N/A',
            'top_aluno_energia': top['total'] if top else 0
        }
    
    # ==================== OPERAÇÕES DE ADMIN ====================
    
    def autenticar_admin(self, username: str, senha_hash: str) -> Optional[Dict[str, Any]]:
        """Autentica administrador."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """SELECT id, username, nome, nivel, ultimo_login 
               FROM administradores 
               WHERE username = ? AND senha_hash = ?""",
            (username.lower(), senha_hash)
        )
        row = cursor.fetchone()
        
        if row:
            cursor.execute(
                "UPDATE administradores SET ultimo_login = ? WHERE username = ?",
                (datetime.now().isoformat(), username.lower())
            )
            conn.commit()
            return dict(row)
        return None
    
    def listar_alunos_admin(self, filtro: str = "", turma: str = "", 
                           ordenar_por: str = "nome", limite: int = 100) -> List[Dict[str, Any]]:
        """Lista alunos com filtros avançados para admin."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        query = """
            SELECT 
                a.id, a.ra_base, a.ra_digito, a.ra_estado,
                a.nome, a.turma, a.data_cadastro,
                COALESCE(SUM(s.energia_kwh), 0) as total_kwh,
                COALESCE(COUNT(s.id), 0) as total_sessoes,
                COALESCE(MAX(s.data_hora), 'Nunca') as ultima_sessao
            FROM alunos a
            LEFT JOIN sessoes s ON a.id = s.aluno_id
            WHERE 1=1
        """
        params = []
        
        if filtro:
            query += " AND (a.nome LIKE ? OR a.ra_base LIKE ?)"
            params.extend([f"%{filtro}%", f"%{filtro}%"])
        
        if turma:
            query += " AND a.turma = ?"
            params.append(turma.upper())
        
        query += f" GROUP BY a.id ORDER BY {ordenar_por} LIMIT ?"
        params.append(limite)
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        
        resultado = []
        for row in rows:
            dados = dict(row)
            dados['ra_completo'] = f"{dados['ra_base']}-{dados['ra_digito']}/{dados['ra_estado']}"
            resultado.append(dados)
        
        return resultado
    
    def resetar_senha_aluno(self, aluno_id: int, nova_senha_hash: str) -> bool:
        """Admin reseta senha de aluno."""
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE alunos SET senha_hash = ? WHERE id = ?",
                (nova_senha_hash, aluno_id)
            )
            conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            print(f"Erro ao resetar senha: {e}")
            return False
    
    def excluir_aluno(self, aluno_id: int) -> bool:
        """Admin exclui aluno e todos os dados."""
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute("DELETE FROM alunos WHERE id = ?", (aluno_id,))
            conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            print(f"Erro ao excluir aluno: {e}")
            return False
    
    def obter_estatisticas_admin(self) -> Dict[str, Any]:
        """Estatísticas completas para dashboard admin."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT 
                COUNT(*) as total_alunos,
                COUNT(DISTINCT turma) as total_turmas
            FROM alunos
        """)
        stats_alunos = dict(cursor.fetchone())
        
        cursor.execute("""
            SELECT 
                COUNT(*) as total_sessoes,
                SUM(energia_kwh) as energia_total,
                SUM(dinheiro_gerado) as dinheiro_total,
                AVG(energia_kwh) as media_energia,
                MAX(energia_kwh) as recorde_energia
            FROM sessoes
        """)
        stats_sessoes = dict(cursor.fetchone())
        
        cursor.execute("""
            SELECT 
                a.turma,
                COUNT(s.id) as sessoes,
                SUM(s.energia_kwh) as energia,
                COUNT(DISTINCT a.id) as alunos_ativos
            FROM alunos a
            LEFT JOIN sessoes s ON a.id = s.aluno_id
            GROUP BY a.turma
            ORDER BY energia DESC
        """)
        turmas = [dict(row) for row in cursor.fetchall()]
        
        cursor.execute("""
            SELECT 
                date(data_hora) as dia,
                COUNT(*) as sessoes,
                SUM(energia_kwh) as energia
            FROM sessoes
            WHERE data_hora >= date('now', '-7 days')
            GROUP BY dia
            ORDER BY dia
        """)
        atividade_recente = [dict(row) for row in cursor.fetchall()]
        
        return {
            **stats_alunos,
            **stats_sessoes,
            'turmas': turmas,
            'atividade_recente': atividade_recente
        }


# Instância global
db = DatabaseManager()
'''

with open('/mnt/kimi/output/sistema_energia/database.py', 'w', encoding='utf-8') as f:
    f.write(database_py)

print("✅ database.py criado")
