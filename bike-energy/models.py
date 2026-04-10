
# Arquivo 1: models.py - Classes de modelo corrigidas e validadas

models_py = '''"""
models.py - Classes de modelo para representar entidades do sistema
CORREÇÕES: Hash seguro com salt, validações robustas em __post_init__, 
           suporte a RA formatado, modelo Administrador completo
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional
import hashlib
import secrets
import re


def hash_senha(senha: str, salt: Optional[str] = None) -> str:
    """
    Cria hash seguro da senha usando SHA-256 com salt aleatório.
    Formato retornado: salt + hash (salt = 16 chars, hash = 64 chars = 80 total)
    """
    if not senha:
        raise ValueError("Senha não pode ser vazia")
    
    if salt is None:
        salt = secrets.token_hex(8)
    
    hash_computado = hashlib.sha256((senha + salt).encode('utf-8')).hexdigest()
    return salt + hash_computado


def verificar_senha(senha: str, hash_armazenado: str) -> bool:
    """
    Verifica se a senha corresponde ao hash armazenado (com salt).
    """
    if not hash_armazenado or len(hash_armazenado) < 80:
        return False
    
    salt = hash_armazenado[:16]
    hash_esperado = hash_senha(senha, salt)
    return secrets.compare_digest(hash_armazenado, hash_esperado)


def gerar_token_recuperacao() -> str:
    """Gera token seguro de 32 caracteres para recuperação de senha."""
    return secrets.token_urlsafe(24)


@dataclass
class Aluno:
    """
    Representa um aluno do sistema.
    RA formatado: BASE-DIGITO/ESTADO (ex: 2024001-X/SP)
    """
    ra_base: str      # Número base do RA
    ra_digito: str    # Dígito verificador (1 caractere)
    ra_estado: str    # Estado/UF (2 caracteres)
    nome: str
    turma: str
    senha_hash: Optional[str] = None
    data_cadastro: Optional[datetime] = None
    
    @property
    def ra_completo(self) -> str:
        """Retorna RA completo formatado: BASE-DIGITO/ESTADO"""
        return f"{self.ra_base}-{self.ra_digito}/{self.ra_estado}"
    
    @property
    def ra(self) -> str:
        """Alias para ra_completo (compatibilidade)"""
        return self.ra_completo
    
    def __post_init__(self):
        """Validações após inicialização."""
        # Validar RA base (3-15 caracteres alfanuméricos)
        self.ra_base = self.ra_base.strip().upper()
        if not self.ra_base or len(self.ra_base) < 3 or len(self.ra_base) > 15:
            raise ValueError("RA base deve ter 3-15 caracteres")
        
        if not re.match(r'^[A-Z0-9]+$', self.ra_base):
            raise ValueError("RA base deve conter apenas letras e números")
        
        # Validar dígito (1 caractere alfanumérico)
        self.ra_digito = self.ra_digito.strip().upper()
        if not self.ra_digito or len(self.ra_digito) != 1:
            raise ValueError("Dígito do RA deve ter exatamente 1 caractere")
        
        if not re.match(r'^[A-Z0-9]$', self.ra_digito):
            raise ValueError("Dígito do RA deve ser letra ou número")
        
        # Validar estado (2 letras)
        self.ra_estado = self.ra_estado.strip().upper()
        if len(self.ra_estado) != 2:
            raise ValueError("Estado deve ter exatamente 2 letras (ex: SP, RJ)")
        
        if not re.match(r'^[A-Z]{2}$', self.ra_estado):
            raise ValueError("Estado deve conter apenas letras (ex: SP, RJ, MG)")
        
        # Validar nome
        self.nome = self.nome.strip()
        if not self.nome or len(self.nome) < 2:
            raise ValueError("Nome deve ter pelo menos 2 caracteres")
        if len(self.nome) > 100:
            raise ValueError("Nome deve ter no máximo 100 caracteres")
        
        # Validar turma
        self.turma = self.turma.strip().upper()
        if not self.turma:
            raise ValueError("Turma é obrigatória")
        if len(self.turma) > 10:
            raise ValueError("Turma deve ter no máximo 10 caracteres")
        
        # Processar senha temporária se existir
        if hasattr(self, '_senha_temp') and self._senha_temp:
            if len(self._senha_temp) < 4:
                raise ValueError("Senha deve ter pelo menos 4 caracteres")
            if len(self._senha_temp) > 128:
                raise ValueError("Senha deve ter no máximo 128 caracteres")
            self.senha_hash = hash_senha(self._senha_temp)
            delattr(self, '_senha_temp')
    
    def definir_senha(self, senha: str):
        """Define senha em texto plano (será hasheada no post_init)."""
        self._senha_temp = senha
    
    def verificar_senha(self, senha: str) -> bool:
        """Verifica se a senha fornecida corresponde ao hash armazenado."""
        if not self.senha_hash:
            return False
        return verificar_senha(senha, self.senha_hash)
    
    def __str__(self) -> str:
        return f"{self.nome} (RA: {self.ra_completo}) - Turma: {self.turma}"
    
    def __repr__(self) -> str:
        return f"Aluno(ra='{self.ra_completo}', nome='{self.nome}', turma='{self.turma}')"


@dataclass
class SessaoEnergia:
    """
    Representa uma sessão de geração de energia na bicicleta.
    """
    aluno_ra: str
    energia_kwh: float
    duracao_minutos: int
    dinheiro_gerado: float
    id: Optional[int] = None
    data_hora: Optional[datetime] = None
    
    # Dados técnicos para estatísticas
    potencia_maxima: float = 0.0  # Watts
    potencia_media: float = 0.0     # Watts
    rpm_maximo: int = 0
    rpm_medio: float = 0.0
    tensao_media: float = 0.0      # Volts
    corrente_media: float = 0.0    # Amperes
    eficiencia: float = 0.0        # kWh por minuto
    
    def __post_init__(self):
        """Validações de dados da sessão."""
        self.aluno_ra = self.aluno_ra.strip().upper()
        
        if not self.aluno_ra:
            raise ValueError("RA do aluno é obrigatório")
        
        if self.energia_kwh < 0:
            raise ValueError("Energia não pode ser negativa")
        
        if self.duracao_minutos <= 0:
            raise ValueError("Duração deve ser maior que zero")
        
        if self.duracao_minutos > 300:
            raise ValueError("Duração máxima é 300 minutos (5 horas)")
        
        if self.dinheiro_gerado < 0:
            raise ValueError("Dinheiro gerado não pode ser negativo")
        
        # Arredondamentos
        self.energia_kwh = round(self.energia_kwh, 6)
        self.dinheiro_gerado = round(self.dinheiro_gerado, 2)
        self.potencia_maxima = round(self.potencia_maxima, 2)
        self.potencia_media = round(self.potencia_media, 2)
        self.rpm_medio = round(self.rpm_medio, 1)
        self.tensao_media = round(self.tensao_media, 2)
        self.corrente_media = round(self.corrente_media, 3)
        self.eficiencia = round(self.eficiencia, 6)
    
    def __str__(self) -> str:
        return (f"Sessão: {self.energia_kwh:.4f} kWh em {self.duracao_minutos}min "
                f"(R$ {self.dinheiro_gerado:.2f})")
    
    def __repr__(self) -> str:
        return (f"SessaoEnergia(aluno_ra='{self.aluno_ra}', "
                f"energia_kwh={self.energia_kwh}, duracao={self.duracao_minutos})")


@dataclass
class TokenRecuperacao:
    """Token para recuperação de senha."""
    ra: str
    token: str
    expira_em: datetime
    usado: bool = False
    
    def __post_init__(self):
        self.ra = self.ra.strip().upper()
        if not self.ra:
            raise ValueError("RA é obrigatório")
        if not self.token or len(self.token) < 20:
            raise ValueError("Token inválido")
    
    @property
    def expirado(self) -> bool:
        """Verifica se o token já expirou."""
        return datetime.now() > self.expira_em
    
    @property
    def valido(self) -> bool:
        """Verifica se o token pode ser usado."""
        return not self.usado and not self.expirado
    
    def __str__(self) -> str:
        status = "válido" if self.valido else ("usado" if self.usado else "expirado")
        return f"Token {status} para RA {self.ra}"


@dataclass
class Administrador:
    """Representa um administrador do sistema."""
    username: str
    senha_hash: str
    nome: str
    nivel: str = "padrao"  # padrao, super
    ultimo_login: Optional[datetime] = None
    
    def __post_init__(self):
        self.username = self.username.strip().lower()
        if not self.username or len(self.username) < 3:
            raise ValueError("Username deve ter pelo menos 3 caracteres")
        if len(self.username) > 50:
            raise ValueError("Username deve ter no máximo 50 caracteres")
        
        self.nome = self.nome.strip()
        if not self.nome:
            raise ValueError("Nome é obrigatório")
        if len(self.nome) > 100:
            raise ValueError("Nome deve ter no máximo 100 caracteres")
        
        if self.nivel not in ['padrao', 'super']:
            raise ValueError("Nível deve ser 'padrao' ou 'super'")
    
    def verificar_senha(self, senha: str) -> bool:
        """Verifica senha do admin."""
        if not self.senha_hash:
            return False
        return verificar_senha(senha, self.senha_hash)
    
    def __str__(self) -> str:
        return f"Admin: {self.nome} ({self.username}) - Nível: {self.nivel}"


class EstatisticasAluno:
    """Agrega estatísticas calculadas de um aluno."""
    
    def __init__(self, ra: str, nome: str, turma: str,
                 total_kwh: float, media_kwh: float, max_kwh: float,
                 total_sessoes: int, total_dinheiro: float):
        self.ra = ra.strip().upper()
        self.nome = nome.strip()
        self.turma = turma.strip().upper()
        self.total_kwh = round(total_kwh, 6)
        self.media_kwh = round(media_kwh, 6)
        self.max_kwh = round(max_kwh, 6)
        self.total_sessoes = max(0, int(total_sessoes))
        self.total_dinheiro = round(total_dinheiro, 2)
        
        # Estatísticas técnicas adicionais
        self.potencia_maxima_atingida = 0.0
        self.rpm_maximo_atingido = 0
        self.eficiencia_media = 0.0
        self.sessao_mais_produtiva = None
        self.hora_mais_produtiva = None
        self.dia_mais_produtivo = None
    
    @property
    def eficiencia(self) -> float:
        """Calcula eficiência: energia média por sessão."""
        if self.total_sessoes == 0:
            return 0.0
        return round(self.total_kwh / self.total_sessoes, 6)
    
    @property
    def economia_co2(self) -> float:
        """Estima CO2 evitado em kg (0.5kg por kWh)."""
        return round(self.total_kwh * 0.5, 2)
    
    def __str__(self) -> str:
        return (f"Estatísticas de {self.nome}:\n"
                f"  Total: {self.total_kwh:.4f} kWh\n"
                f"  Média: {self.media_kwh:.4f} kWh/sessão\n"
                f"  Máximo: {self.max_kwh:.4f} kWh\n"
                f"  Sessões: {self.total_sessoes}\n"
                f"  Dinheiro: R$ {self.total_dinheiro:.2f}")
    
    def __repr__(self) -> str:
        return (f"EstatisticasAluno(ra='{self.ra}', total_kwh={self.total_kwh}, "
                f"sessoes={self.total_sessoes})")


@dataclass
class EstatisticasGerais:
    """Estatísticas agregadas de toda a turma/escola."""
    
    total_geral_kwh: float
    media_geral_kwh: float
    max_geral_kwh: float
    total_alunos_ativos: int
    total_sessoes: int
    top_aluno_nome: str
    top_aluno_ra: str
    top_aluno_energia: float
    
    def __post_init__(self):
        self.total_geral_kwh = round(self.total_geral_kwh, 6)
        self.media_geral_kwh = round(self.media_geral_kwh, 6)
        self.max_geral_kwh = round(self.max_geral_kwh, 6)
        self.total_alunos_ativos = max(0, int(self.total_alunos_ativos))
        self.total_sessoes = max(0, int(self.total_sessoes))
        self.top_aluno_energia = round(self.top_aluno_energia, 6)
    
    @property
    def co2_evitado(self) -> float:
        """CO2 total evitado pela escola."""
        return round(self.total_geral_kwh * 0.5, 2)
    
    @property
    def arvores_equivalentes(self) -> float:
        """Árvores necessárias para absorver equivalente de CO2."""
        return round(self.co2_evitado / 20, 1)
    
    def __str__(self) -> str:
        return (f"Estatísticas Gerais da Escola:\n"
                f"  Energia Total: {self.total_geral_kwh:.4f} kWh\n"
                f"  Média por Sessão: {self.media_geral_kwh:.4f} kWh\n"
                f"  Recorde: {self.max_geral_kwh:.4f} kWh\n"
                f"  Alunos Ativos: {self.total_alunos_ativos}\n"
                f"  Total de Sessões: {self.total_sessoes}\n"
                f"  Campeão: {self.top_aluno_nome}")
    
    def __repr__(self) -> str:
        return (f"EstatisticasGerais(total_kwh={self.total_geral_kwh}, "
                f"alunos={self.total_alunos_ativos})")


# Classe para estatísticas detalhadas (modo nerd)
@dataclass
class EstatisticasNerd:
    """Estatísticas técnicas detalhadas para análise profunda."""
    
    # Dados da sessão atual/última
    potencia_tempo_real: list = field(default_factory=list)
    rpm_tempo_real: list = field(default_factory=list)
    tensao_tempo_real: list = field(default_factory=list)
    corrente_tempo_real: list = field(default_factory=list)
    
    # Análises
    desvio_padrao_potencia: float = 0.0
    variancia_potencia: float = 0.0
    picos_potencia: list = field(default_factory=list)
    
    # Eficiência temporal
    energia_por_minuto: list = field(default_factory=list)
    potencia_por_faixa_rpm: dict = field(default_factory=dict)
    
    # Comparativos
    percentil_no_ranking: float = 0.0
    comparacao_turma: dict = field(default_factory=dict)
    
    def calcular_estatisticas_avancadas(self):
        """Calcula estatísticas avançadas dos dados coletados."""
        import statistics
        
        if self.potencia_tempo_real and len(self.potencia_tempo_real) > 1:
            potencias = [p[1] for p in self.potencia_tempo_real]
            self.desvio_padrao_potencia = round(statistics.stdev(potencias), 2)
            self.variancia_potencia = round(statistics.variance(potencias), 2)
        
        return self
'''

with open('/mnt/kimi/output/sistema_energia/models.py', 'w', encoding='utf-8') as f:
    f.write(models_py)

print("✅ models.py criado")
