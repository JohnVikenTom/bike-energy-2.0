"""
business.py - Lógica de negócio com distinção entre real e simulado
CORREÇÕES: Limpeza de memória, validações, tratamento de erros, thread-safety,
           Suporte a RA com dígito verificador e estado separados
NOVO: Estatísticas nerds com gráficos detalhados
"""

import threading
from typing import List, Optional, Tuple, Dict
from datetime import datetime

from database import DatabaseManager, db
from models import Aluno, SessaoEnergia, EstatisticasAluno, EstatisticasGerais, hash_senha
from bike_hardware import BikeHardwareInterface, BikeHardwareSimulado, LeituraHardware


class AlunoService:
    """Serviço de gestão de alunos."""

    def __init__(self, database: DatabaseManager = db):
        self.db = database

    def cadastrar(self, ra_base: str, ra_digito: str, ra_estado: str,
                  nome: str, turma: str, senha: str) -> Tuple[bool, str]:
        """Cadastra novo aluno com senha e RA formatado."""
        try:
            # Validações prévias
            if not senha or len(senha) < 4:
                return False, "Senha deve ter pelo menos 4 caracteres!"
            
            if len(senha) > 128:
                return False, "Senha muito longa (máx 128 caracteres)!"

            senha_hash = hash_senha(senha)

            # Criar objeto para validação
            aluno = Aluno(
                ra_base=ra_base,
                ra_digito=ra_digito,
                ra_estado=ra_estado,
                nome=nome,
                turma=turma,
                senha_hash=senha_hash
            )

            if self.db.cadastrar_aluno(aluno.ra_base, aluno.ra_digito, aluno.ra_estado,
                                       aluno.nome, aluno.turma, senha_hash):
                return True, f"Aluno {aluno.nome} cadastrado com sucesso!"
            else:
                return False, f"Erro: RA {aluno.ra_completo} já está cadastrado."

        except ValueError as e:
            return False, f"Erro de validação: {e}"
        except Exception as e:
            return False, f"Erro inesperado: {e}"

    def autenticar(self, ra_base: str, ra_digito: str, ra_estado: str, 
                   senha: str) -> Optional[Aluno]:
        """Autentica aluno pelo RA completo e senha."""
        try:
            senha_hash = hash_senha(senha)
            dados = self.db.autenticar_aluno(ra_base, ra_digito, ra_estado, senha_hash)

            if dados:
                return Aluno(
                    ra_base=dados['ra_base'],
                    ra_digito=dados['ra_digito'],
                    ra_estado=dados['ra_estado'],
                    nome=dados['nome'],
                    turma=dados['turma'],
                    senha_hash=dados.get('senha_hash'),
                    data_cadastro=dados.get('data_cadastro')
                )
            return None
        except Exception as e:
            print(f"Erro na autenticação: {e}")
            return None

    def verificar_existencia(self, ra_base: str, ra_digito: str, ra_estado: str) -> bool:
        """Verifica se um RA já existe."""
        return self.db.buscar_aluno(ra_base, ra_digito, ra_estado) is not None

    def alterar_senha(self, ra_base: str, ra_digito: str, ra_estado: str,
                      senha_atual: str, nova_senha: str) -> Tuple[bool, str]:
        """Altera a senha de um aluno."""
        try:
            senha_atual_hash = hash_senha(senha_atual)
            if not self.db.verificar_senha(ra_base, ra_digito, ra_estado, senha_atual_hash):
                return False, "Senha atual incorreta!"

            if not nova_senha or len(nova_senha) < 4:
                return False, "Nova senha deve ter pelo menos 4 caracteres!"

            if len(nova_senha) > 128:
                return False, "Nova senha muito longa!"

            nova_senha_hash = hash_senha(nova_senha)
            if self.db.alterar_senha(ra_base, ra_digito, ra_estado, nova_senha_hash):
                return True, "Senha alterada com sucesso!"
            return False, "Erro ao alterar senha."
            
        except Exception as e:
            return False, f"Erro: {e}"

    def listar_por_turma(self, turma: Optional[str] = None) -> List[Aluno]:
        """Lista alunos, opcionalmente filtrados por turma."""
        dados = self.db.listar_alunos(turma)
        alunos = []
        for d in dados:
            try:
                alunos.append(Aluno(
                    ra_base=d['ra_base'],
                    ra_digito=d['ra_digito'],
                    ra_estado=d['ra_estado'],
                    nome=d['nome'],
                    turma=d['turma']
                ))
            except ValueError:
                continue
        return alunos


class SessaoService:
    """Serviço de gestão de sessões de energia com hardware real ou simulado."""

    VALOR_KWH_REAL = 2.50      # R$ 2,50 por kWh
    VALOR_KWH_SIMULADO = 0.00  # R$ 0,00 - apenas para testes

    def __init__(self, database: DatabaseManager = db, 
                 usar_simulador: bool = False,
                 velocidade_simulacao: float = 1.0):
        self.db = database
        self.hardware = None
        self.usar_simulador = usar_simulador
        self.velocidade_simulacao = max(0.1, min(100.0, velocidade_simulacao))
        self._sessao_ativa = False
        self._lock = threading.Lock()
        self._limpar_dados()

    def _limpar_dados(self):
        """Limpa dados da sessão para evitar vazamento de memória."""
        with self._lock:
            self._dados_sessao = {
                'ra_completo': None,
                'energia_kwh': 0.0,
                'duracao_segundos': 0,
                'potencia_media': 0.0,
                'rpm_medio': 0,
                'leituras': [],
                'duracao_minutos': 5,
                'potencia_maxima': 0.0,
                'rpm_maximo': 0,
                'tensao_media': 0.0,
                'corrente_media': 0.0
            }

    def conectar_hardware(self) -> bool:
        """Conecta ao hardware real ou simulado."""
        try:
            if self.usar_simulador:
                # USA O NOVO SIMULADOR ALEATÓRIO
                from bike_simulator import BikeSensorSimulator
                self.hardware = BikeSensorSimulator(
                    modo_realista=True,
                    velocidade=self.velocidade_simulacao
                )
                print(f"🧪 Modo SIMULAÇÃO ativado (velocidade: {self.velocidade_simulacao}x)")
            else:
                # Hardware real CH340
                from bike_hardware import BikeHardwareInterface
                self.hardware = BikeHardwareInterface()
                print("🔌 Modo HARDWARE REAL (CH340)")
            
            return self.hardware.conectar()
            
        except Exception as e:
            print(f"❌ Erro ao conectar: {e}")
            import traceback
            traceback.print_exc()
            return False

    def listar_portas(self) -> List[str]:
        """Lista portas disponíveis (apenas hardware real)."""
        from bike_hardware import BikeHardwareInterface
        temp = BikeHardwareInterface()
        return temp.listar_portas_disponiveis()

    def iniciar_sessao(self, ra_completo: str, callback_progresso: Optional[callable] = None, 
                       duracao_minutos: int = 5) -> bool:
        """Inicia uma sessão de pedalada com monitoramento real."""
        # Validar RA
        aluno = self.db.buscar_aluno_por_ra_completo(ra_completo)
        if not aluno:
            print("❌ Aluno não encontrado")
            return False

        # Validar duração
        if not 1 <= duracao_minutos <= 300:
            print(f"❌ Duração inválida: {duracao_minutos}")
            return False

        # Conectar hardware se necessário
        if not self.hardware:
            if not self.conectar_hardware():
                return False

        with self._lock:
            self._sessao_ativa = True
            self._limpar_dados()
            self._dados_sessao['ra_completo'] = ra_completo
            self._dados_sessao['duracao_minutos'] = duracao_minutos

        def processar_leitura(leitura):
            """Processa cada leitura do hardware/simulador."""
            with self._lock:
                # Converter LeituraBicicleta para formato interno
                self._dados_sessao['energia_kwh'] = leitura.energia_kwh
                self._dados_sessao['duracao_segundos'] = leitura.duracao_segundos
                
                # Limitar buffer
                if len(self._dados_sessao['leituras']) >= 1000:
                    self._dados_sessao['leituras'].pop(0)
                
                self._dados_sessao['leituras'].append({
                    'potencia': leitura.potencia_instantanea_watts,
                    'rpm': leitura.rpm,
                    'tensao': getattr(leitura, 'tensao_volts', 12.0),
                    'corrente': getattr(leitura, 'corrente_amperes', 0.0),
                    'timestamp': leitura.timestamp
                })

                # Atualizar máximos
                if leitura.potencia_instantanea_watts > self._dados_sessao['potencia_maxima']:
                    self._dados_sessao['potencia_maxima'] = leitura.potencia_instantanea_watts
                if leitura.rpm > self._dados_sessao['rpm_maximo']:
                    self._dados_sessao['rpm_maximo'] = leitura.rpm

                # Recalcular médias
                n = len(self._dados_sessao['leituras'])
                if n > 0:
                    self._dados_sessao['potencia_media'] = sum(
                        l['potencia'] for l in self._dados_sessao['leituras']
                    ) / n
                    self._dados_sessao['rpm_medio'] = sum(
                        l['rpm'] for l in self._dados_sessao['leituras']
                    ) / n

            if callback_progresso:
                callback_progresso(leitura)

        try:
            # Iniciar monitoramento (funciona para simulador e real)
            self.hardware.iniciar_monitoramento(callback=processar_leitura)
            
            print(f"✅ Sessão iniciada para {ra_completo}")
            return True
            
        except Exception as e:
            print(f"❌ Erro ao iniciar: {e}")
            import traceback
            traceback.print_exc()
            self._sessao_ativa = False
            return False

    def parar_sessao(self) -> Tuple[bool, str, Optional[SessaoEnergia], bool]:
        """Para a sessão e salva resultados."""
        with self._lock:
            if not self._sessao_ativa:
                return False, "Nenhuma sessão ativa", None, self.usar_simulador

        try:
            # Parar monitoramento
            if hasattr(self.hardware, 'parar_monitoramento'):
                self.hardware.parar_monitoramento()
            
            # Obter resumo
            if hasattr(self.hardware, 'obter_resumo_sessao'):
                resumo = self.hardware.obter_resumo_sessao()
            else:
                resumo = {
                    'energia_total_kwh': self._dados_sessao['energia_kwh'],
                    'duracao_segundos': self._dados_sessao['duracao_segundos'],
                    'potencia_media_w': self._dados_sessao.get('potencia_media', 0),
                    'potencia_maxima_w': self._dados_sessao.get('potencia_maxima', 0),
                    'rpm_medio': self._dados_sessao.get('rpm_medio', 0),
                    'rpm_maximo': self._dados_sessao.get('rpm_maximo', 0),
                    'tensao_media_v': self._dados_sessao.get('tensao_media', 0),
                    'corrente_media_a': self._dados_sessao.get('corrente_media', 0),
                }

            with self._lock:
                self._sessao_ativa = False

            # Calcular dinheiro
            if self.usar_simulador:
                valor_kwh = self.VALOR_KWH_SIMULADO
                prefixo = "🧪 MODO TESTE: "
            else:
                valor_kwh = self.VALOR_KWH_REAL
                prefixo = "⚡ "

            dinheiro = round(resumo['energia_total_kwh'] * valor_kwh, 2)
            duracao_min = max(1, resumo['duracao_segundos'] // 60)

            # Criar objeto sessão
            ra_completo = self._dados_sessao.get('ra_completo', 'UNKNOWN')
            
            sessao = SessaoEnergia(
                aluno_ra=ra_completo,
                energia_kwh=resumo['energia_total_kwh'],
                duracao_minutos=duracao_min,
                dinheiro_gerado=dinheiro,
                potencia_maxima=resumo.get('potencia_maxima_w', 0),
                potencia_media=resumo.get('potencia_media_w', 0),
                rpm_maximo=resumo.get('rpm_maximo', 0),
                rpm_medio=resumo.get('rpm_medio', 0),
                tensao_media=resumo.get('tensao_media_v', 0),
                corrente_media=resumo.get('corrente_media_a', 0)
            )

            # Mensagem apropriada
            if self.usar_simulador:
                msg = (f"{prefixo}Sessão de teste!\n"
                       f"   Energia: {sessao.energia_kwh:.6f} kWh\n"
                       f"   Duração: {duracao_min} min\n"
                       f"   💡 Dinheiro NÃO creditado (modo teste)")
            else:
                msg = (f"{prefixo}Sessão real completada!\n"
                       f"   Energia: {sessao.energia_kwh:.6f} kWh\n"
                       f"   Duração: {duracao_min} min\n"
                       f"   💰 Eco-Coins: R$ {dinheiro:.2f}")

            # Salvar no banco (apenas se não for simulação)
            if not self.usar_simulador:
                self.db.registrar_sessao(
                    sessao.aluno_ra,
                    sessao.energia_kwh,
                    sessao.duracao_minutos,
                    sessao.dinheiro_gerado,
                    resumo
                )

            self._limpar_dados()
            return True, msg, sessao, self.usar_simulador

        except Exception as e:
            import traceback
            traceback.print_exc()
            return False, f"Erro: {e}", None, self.usar_simulador

    def obter_status_tempo_real(self) -> dict:
        """Retorna status atual da sessão em andamento."""
        with self._lock:
            if not self._sessao_ativa:
                return {'ativo': False}

            leituras = self._dados_sessao['leituras']
            
            return {
                'ativo': True,
                'energia_kwh': self._dados_sessao['energia_kwh'],
                'duracao_segundos': self._dados_sessao['duracao_segundos'],
                'potencia_atual': leituras[-1]['potencia'] if leituras else 0,
                'rpm_atual': leituras[-1]['rpm'] if leituras else 0,
                'potencia_media': self._dados_sessao['potencia_media'],
                'rpm_medio': self._dados_sessao['rpm_medio'],
                'potencia_maxima': self._dados_sessao['potencia_maxima'],
                'rpm_maximo': self._dados_sessao['rpm_maximo'],
                'modo': 'simulado' if self.usar_simulador else 'real',
                'duracao_total': self._dados_sessao['duracao_minutos']
            }

    def desconectar(self):
        """Desconecta do hardware."""
        if self.hardware:
            try:
                if hasattr(self.hardware, 'desconectar'):
                    self.hardware.desconectar()
                elif hasattr(self.hardware, 'parar_monitoramento'):
                    self.hardware.parar_monitoramento()
            except Exception as e:
                print(f"Erro ao desconectar: {e}")
            finally:
                self.hardware = None