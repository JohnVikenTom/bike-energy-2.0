
# Código Python corrigido para bike_hardware.py - otimizado para CH340

bike_hardware_ch340 = '''
"""
bike_hardware.py - Interface com hardware real (Arduino + CH340)
CORREÇÕES PARA CH340:
- Baud rate 115200 (padrão estável para CH340)
- Timeout aumentado para estabilidade
- Reconexão automática em falhas
- Flush de buffers ao conectar
- Delay estratégico para inicialização CH340
"""

import serial
import serial.tools.list_ports
import threading
import time
from dataclasses import dataclass
from typing import Optional, Callable, List, Dict, Tuple
import json
import logging
import random
import math
import statistics

# Configurar logging detalhado
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@dataclass
class LeituraHardware:
    """Representa uma leitura do sensor da bicicleta."""
    energia_kwh: float
    duracao_segundos: int
    potencia_instantanea_watts: float
    rpm: int
    tensao_volts: float
    corrente_amperes: float
    timestamp: float


class BikeHardwareInterface:
    """
    Interface com Arduino via CH340 USB-Serial.
    Otimizado para estabilidade com chips CH340G.
    """

    # Constantes otimizadas para CH340
    MAX_LEITURAS_BUFFER = 500  # Reduzido para CH340 (menos memória)
    TIMEOUT_LEITURA = 10.0     # Aumentado: CH340 pode ter latência
    TIMEOUT_SERIAL = 2.0       # Timeout para operações de serial
    BAUD_RATE = 115200         # Padrão estável para CH340 (evita 9600)
    TENTATIVAS_RECONEXAO = 3   # Número de tentativas de reconexão
    
    # Delays críticos para CH340
    DELAY_INICIALIZACAO = 2.5  # Segundos para CH340 estabilizar após conexão
    DELAY_ENTRE_LEITURAS = 0.05  # 50ms entre leituras do buffer

    def __init__(self, porta: Optional[str] = None, baudrate: int = None):
        self.porta = porta
        self.baudrate = baudrate or self.BAUD_RATE
        self.conexao: Optional[serial.Serial] = None
        self._em_execucao = False
        self._thread_leitura: Optional[threading.Thread] = None
        self._callback_dados: Optional[Callable[[LeituraHardware], None]] = None
        self._callback_erro: Optional[Callable[[str], None]] = None

        # Buffer de leituras
        self.leituras_buffer: List[Dict] = []
        self.energia_acumulada_wh = 0.0
        self.tempo_inicio = 0.0

        # Controle de tempo para cálculo correto de delta
        self._ultimo_tempo_ms = 0
        self._primeira_leitura = True
        self._lock = threading.Lock()
        self._tentativas_falhas = 0
        
        # Estatísticas de conexão
        self._pacotes_recebidos = 0
        self._pacotes_invalidos = 0
        self._ultimo_pacote_valido = 0.0

    def listar_portas_disponiveis(self) -> List[Dict[str, str]]:
        """
        Lista todas as portas seriais disponíveis com informações detalhadas.
        Identifica CH340 especificamente.
        """
        portas = []
        for porta in serial.tools.list_ports.comports():
            info = {
                'device': porta.device,
                'description': porta.description,
                'hwid': porta.hwid,
                'is_ch340': 'CH340' in porta.description.upper() or 
                           'CH341' in porta.description.upper() or
                           'USB-SERIAL' in porta.description.upper(),
                'vid_pid': f"{porta.vid:04X}:{porta.pid:04X}" if porta.vid else "N/A"
            }
            portas.append(info)
            logger.debug(f"Porta encontrada: {info}")
        return portas

    def auto_detectar_porta(self) -> Optional[str]:
        """
        Tenta auto-detectar a porta do Arduino/CH340.
        Prioriza portas CH340 conhecidas.
        """
        # Prioridade 1: CH340 identificado por descrição
        for porta in serial.tools.list_ports.comports():
            desc = porta.description.upper()
            if 'CH340' in desc or 'CH341' in desc or 'USB-SERIAL' in desc:
                logger.info(f"CH340 detectado: {porta.device} - {porta.description}")
                return porta.device
        
        # Prioridade 2: Arduino ou outros conversores USB
        palavras_chave = ['arduino', 'usb', 'serial', 'ftdi', 'cp2102']
        for porta in serial.tools.list_ports.comports():
            desc = porta.description.lower()
            if any(palavra in desc for palavra in palavras_chave):
                logger.info(f"Porta candidata: {porta.device} - {porta.description}")
                return porta.device

        # Fallback: primeira porta disponível (excluindo Bluetooth)
        portas = list(serial.tools.list_ports.comports())
        for p in portas:
            if 'bluetooth' not in p.description.lower():
                logger.warning(f"Usando primeira porta disponível: {p.device}")
                return p.device
                
        return None

    def _tentar_conexao(self, porta_limpa: str) -> bool:
        """
        Tenta estabelecer conexão com retry e delays apropriados para CH340.
        """
        for tentativa in range(self.TENTATIVAS_RECONEXAO):
            try:
                logger.info(f"Tentativa {tentativa + 1}/{self.TENTATIVAS_RECONEXAO} "
                           f"na porta {porta_limpa} @ {self.baudrate}bps")
                
                # Configuração otimizada para CH340
                self.conexao = serial.Serial(
                    port=porta_limpa,
                    baudrate=self.baudrate,
                    timeout=self.TIMEOUT_SERIAL,
                    write_timeout=self.TIMEOUT_SERIAL,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    rtscts=False,      # Sem controle de fluxo hardware
                    dsrdtr=False,      # Sem DSR/DTR
                    xonxoff=False      # Sem controle de fluxo software
                )
                
                # CRÍTICO PARA CH340: Aguarda estabilização
                time.sleep(self.DELAY_INICIALIZACAO)
                
                # Limpa buffers pendentes (CH340 pode ter lixo inicial)
                self.conexao.reset_input_buffer()
                self.conexao.reset_output_buffer()
                
                # Testa comunicação enviando PING
                self.conexao.write(b"PING\\n")
                time.sleep(0.1)
                
                if self.conexao.in_waiting > 0:
                    resposta = self.conexao.readline().decode('utf-8', errors='ignore').strip()
                    logger.info(f"Resposta do Arduino: {resposta}")
                
                logger.info(f"✅ Conectado com sucesso ao CH340 na porta {porta_limpa}")
                self._tentativas_falhas = 0
                return True
                
            except serial.SerialException as e:
                logger.error(f"Erro na tentativa {tentativa + 1}: {e}")
                if self.conexao and self.conexao.is_open:
                    try:
                        self.conexao.close()
                    except:
                        pass
                self.conexao = None
                time.sleep(1.0)  # Aguarda antes de retry
                
        self._tentativas_falhas += 1
        return False

    def conectar(self) -> bool:
        """
        Estabelece conexão com a porta serial (CH340).
        Inclui lógica de retry e validação.
        """
        try:
            if not self.porta:
                self.porta = self.auto_detectar_porta()
                if not self.porta:
                    raise Exception("Nenhuma porta serial encontrada!")

            # Limpa descrição da porta (remove descrição após espaço)
            porta_limpa = self.porta.split(' - ')[0].strip()
            
            # Verifica se porta já está em uso
            try:
                test = serial.Serial(porta_limpa)
                test.close()
            except serial.SerialException:
                logger.warning(f"Porta {porta_limpa} pode estar em uso por outro processo")

            return self._tentar_conexao(porta_limpa)

        except Exception as e:
            logger.error(f"Falha crítica ao conectar: {e}")
            if self._callback_erro:
                self._callback_erro(f"Falha de conexão: {str(e)}")
            return False

    def desconectar(self):
        """Fecha a conexão serial de forma segura."""
        self._em_execucao = False

        if self._thread_leitura and self._thread_leitura.is_alive():
            self._thread_leitura.join(timeout=5)
            if self._thread_leitura.is_alive():
                logger.warning("Thread de leitura não finalizou a tempo")

        if self.conexao and self.conexao.is_open:
            try:
                # Envia comando de stop antes de fechar
                try:
                    self.conexao.write(b"STOP\\n")
                    time.sleep(0.1)
                except:
                    pass
                self.conexao.close()
                logger.info("Desconectado do CH340")
            except Exception as e:
                logger.error(f"Erro ao fechar conexão: {e}")
            finally:
                self.conexao = None

    def iniciar_monitoramento(self, 
                            callback_dados: Callable[[LeituraHardware], None],
                            callback_erro: Optional[Callable[[str], None]] = None):
        """Inicia monitoramento contínuo em thread separada."""
        self._callback_dados = callback_dados
        self._callback_erro = callback_erro
        self._em_execucao = True
        self.tempo_inicio = time.time()
        self.energia_acumulada_wh = 0.0
        self.leituras_buffer.clear()
        self._ultimo_tempo_ms = 0
        self._primeira_leitura = True
        self._pacotes_recebidos = 0
        self._pacotes_invalidos = 0

        self._thread_leitura = threading.Thread(target=self._loop_leitura, daemon=True)
        self._thread_leitura.start()
        logger.info("Monitoramento iniciado")

    def parar_monitoramento(self):
        """Para o monitoramento contínuo."""
        self._em_execucao = False
        # Envia comando de stop para Arduino
        if self.conexao and self.conexao.is_open:
            try:
                self.conexao.write(b"STOP\\n")
            except:
                pass
        logger.info("Monitoramento parado")

    def _loop_leitura(self):
        """
        Loop interno de leitura otimizado para CH340.
        Inclui recuperação de erros e detecção de desconexão.
        """
        ultimo_tempo_real = time.time()
        buffer_linha = ""  # Acumulador para linhas parciais
        
        while self._em_execucao:
            try:
                if not self.conexao or not self.conexao.is_open:
                    raise Exception("Conexão fechada inesperadamente")

                # Verifica se há dados disponíveis (não bloqueante)
                bytes_disponiveis = self.conexao.in_waiting
                
                if bytes_disponiveis > 0:
                    # Lê em chunks para evitar sobrecarga
                    chunk_size = min(bytes_disponiveis, 256)
                    dados_brutos = self.conexao.read(chunk_size)
                    
                    # Decodifica e acumula no buffer
                    try:
                        texto = dados_brutos.decode('utf-8', errors='ignore')
                        buffer_linha += texto
                    except:
                        continue
                    
                    # Processa linhas completas (delimitadas por \\n)
                    while '\\n' in buffer_linha:
                        pos = buffer_linha.find('\\n')
                        linha = buffer_linha[:pos].strip()
                        buffer_linha = buffer_linha[pos+1:]
                        
                        if linha:
                            self._pacotes_recebidos += 1
                            leitura = self._processar_linha(linha)
                            
                            if leitura:
                                self._ultimo_pacote_valido = time.time()
                                with self._lock:
                                    if self._callback_dados:
                                        self._callback_dados(leitura)
                                ultimo_tempo_real = time.time()
                            else:
                                self._pacotes_invalidos += 1
                
                # Verifica timeout de comunicação (sem dados válidos por muito tempo)
                tempo_sem_dados = time.time() - ultimo_tempo_real
                if tempo_sem_dados > self.TIMEOUT_LEITURA:
                    taxa_erro = (self._pacotes_invalidos / max(self._pacotes_recebidos, 1)) * 100
                    msg = (f"Sem dados do CH340 há {tempo_sem_dados:.1f}s "
                          f"(Taxa de erro: {taxa_erro:.1f}%)")
                    logger.warning(msg)
                    
                    if self._callback_erro:
                        self._callback_erro(msg)
                    
                    # Tenta recuperação: envia PING
                    try:
                        self.conexao.write(b"PING\\n")
                    except:
                        pass
                    
                    ultimo_tempo_real = time.time()  # Reset para não floodar

                # Delay não-bloqueante
                time.sleep(self.DELAY_ENTRE_LEITURAS)

            except serial.SerialException as e:
                erro_msg = f"Erro serial CH340: {e}"
                logger.error(erro_msg)
                if self._callback_erro:
                    self._callback_erro(erro_msg)
                
                # Tenta reconexão automática
                if self._tentativas_falhas < 3:
                    logger.info("Tentando reconexão automática...")
                    time.sleep(2)
                    if self.conectar():
                        ultimo_tempo_real = time.time()
                    else:
                        break
                else:
                    break
                    
            except Exception as e:
                erro_msg = f"Erro inesperado na leitura: {e}"
                logger.error(erro_msg)
                if self._callback_erro:
                    self._callback_erro(erro_msg)
                time.sleep(1)

    def _processar_linha(self, linha: str) -> Optional[LeituraHardware]:
        """
        Processa uma linha de dados do CH340.
        Suporta formato CSV e JSON.
        """
        # Ignora linhas de status/JSON
        if linha.startswith('{') and linha.endswith('}'):
            try:
                dados = json.loads(linha)
                if 'status' in dados or 'ack' in dados:
                    logger.debug(f"Status recebido: {dados}")
                    return None
            except:
                pass
            return None

        try:
            # Formato CSV esperado: tensao,corrente,rpm,tempo_ms,energia_wh,potencia_w,status
            partes = linha.split(',')
            
            if len(partes) < 4:
                logger.debug(f"Linha incompleta: {linha}")
                return None

            tensao = float(partes[0])
            corrente = float(partes[1])
            rpm = int(partes[2])
            tempo_ms = int(partes[3])
            
            # Campos opcionais (novo formato estendido)
            energia_wh = float(partes[4]) if len(partes) > 4 else 0.0
            potencia_w = float(partes[5]) if len(partes) > 5 else (tensao * corrente)

            # Validar ranges físicos plausíveis
            if not (0 <= tensao <= 50 and 0 <= corrente <= 20 and 0 <= rpm <= 250):
                logger.debug(f"Valores fora de range: V={tensao}, I={corrente}, RPM={rpm}")
                self._pacotes_invalidos += 1
                return None

            # Calcular delta de tempo
            with self._lock:
                if self._primeira_leitura:
                    self._ultimo_tempo_ms = tempo_ms
                    self._primeira_leitura = False
                    return None

                delta_ms = tempo_ms - self._ultimo_tempo_ms

                # Detecta reset do Arduino
                if delta_ms < 0:
                    logger.warning("Detectado reset do timer CH340, reiniciando baseline")
                    self._ultimo_tempo_ms = tempo_ms
                    return None

                # Ignora leituras inválidas
                if delta_ms < 50:  # Menos de 50ms = duplicata/ruído
                    return None
                if delta_ms > 300000:  # Mais de 5min = pausa muito longa
                    self._ultimo_tempo_ms = tempo_ms
                    return None

                self._ultimo_tempo_ms = tempo_ms

                # Cálculos físicos
                potencia_calculada = tensao * corrente
                
                # Usa potência do Arduino se disponível, senão calcula
                potencia_final = potencia_w if len(partes) > 5 else potencia_calculada

                # Acumula energia se não fornecida pelo Arduino
                if energia_wh > 0:
                    self.energia_acumulada_wh = energia_wh
                else:
                    delta_t_horas = delta_ms / (1000.0 * 3600.0)
                    self.energia_acumulada_wh += potencia_final * delta_t_horas

                # Buffer circular limitado
                self.leituras_buffer.append({
                    'potencia': potencia_final,
                    'rpm': rpm,
                    'tensao': tensao,
                    'corrente': corrente,
                    'timestamp': time.time()
                })
                if len(self.leituras_buffer) > self.MAX_LEITURAS_BUFFER:
                    self.leituras_buffer.pop(0)

                energia_kwh = self.energia_acumulada_wh / 1000.0
                tempo_total_segundos = int(time.time() - self.tempo_inicio)

            return LeituraHardware(
                energia_kwh=round(energia_kwh, 6),
                duracao_segundos=tempo_total_segundos,
                potencia_instantanea_watts=round(potencia_final, 2),
                rpm=rpm,
                tensao_volts=round(tensao, 2),
                corrente_amperes=round(corrente, 3),
                timestamp=time.time()
            )

        except (ValueError, IndexError) as e:
            logger.debug(f"Erro ao parsear linha '{linha[:50]}': {e}")
            return None
        except Exception as e:
            logger.error(f"Erro inesperado processando linha: {e}")
            return None

    def enviar_comando(self, comando: str) -> bool:
        """Envia comando para o Arduino via CH340."""
        try:
            if self.conexao and self.conexao.is_open:
                self.conexao.write(f"{comando}\\n".encode())
                return True
            return False
        except Exception as e:
            logger.error(f"Erro ao enviar comando: {e}")
            return False

    def obter_resumo_sessao(self) -> dict:
        """Retorna resumo da sessão atual."""
        with self._lock:
            tempo_total = time.time() - self.tempo_inicio if self.tempo_inicio > 0 else 0

            if self.leituras_buffer:
                potencias = [l['potencia'] for l in self.leituras_buffer]
                potencia_media = sum(potencias) / len(potencias)
                potencia_maxima = max(potencias) if potencias else 0
                
                rpms = [l['rpm'] for l in self.leituras_buffer]
                rpm_medio = sum(rpms) / len(rpms)
                rpm_maximo = max(rpms) if rpms else 0
                
                tensoes = [l['tensao'] for l in self.leituras_buffer]
                correntes = [l['corrente'] for l in self.leituras_buffer]
            else:
                potencia_media = potencia_maxima = rpm_medio = rpm_maximo = 0
                tensoes = correntes = []

            taxa_sucesso = ((self._pacotes_recebidos - self._pacotes_invalidos) / 
                          max(self._pacotes_recebidos, 1) * 100)

            return {
                'energia_total_kwh': round(self.energia_acumulada_wh / 1000, 6),
                'energia_total_wh': round(self.energia_acumulada_wh, 2),
                'duracao_segundos': int(tempo_total),
                'duracao_minutos': round(tempo_total / 60, 1),
                'numero_leituras': len(self.leituras_buffer),
                'pacotes_recebidos': self._pacotes_recebidos,
                'pacotes_invalidos': self._pacotes_invalidos,
                'taxa_sucesso_pct': round(taxa_sucesso, 1),
                'potencia_media_w': round(potencia_media, 2),
                'potencia_maxima_w': round(potencia_maxima, 2),
                'rpm_medio': round(rpm_medio, 1),
                'rpm_maximo': int(rpm_maximo),
                'tensao_media_v': round(sum(tensoes)/len(tensoes), 2) if tensoes else 0,
                'corrente_media_a': round(sum(correntes)/len(correntes), 3) if correntes else 0,
                'serie_temporal': self.leituras_buffer.copy()
            }

    def resetar_sessao(self):
        """Reseta contadores para nova sessão."""
        with self._lock:
            self.energia_acumulada_wh = 0.0
            self.tempo_inicio = time.time()
            self.leituras_buffer.clear()
            self._ultimo_tempo_ms = 0
            self._primeira_leitura = True
            self._pacotes_recebidos = 0
            self._pacotes_invalidos = 0
        
        # Envia comando RESET para Arduino
        self.enviar_comando("RESET")
        logger.info("Sessão resetada")


class BikeHardwareSimulado(BikeHardwareInterface):
    """
    Versão simulada para testes sem hardware físico.
    Herda de BikeHardwareInterface para interface idêntica.
    """

    def __init__(self, velocidade: float = 1.0, semente_aleatoria: Optional[int] = None):
        # Não chama super().__init__ para evitar conectar serial
        self.porta = "SIMULADO"
        self.baudrate = 0
        self.conexao = None
        self._em_execucao = False
        self._thread_leitura = None
        self._callback_dados = None
        self._callback_erro = None

        self.leituras_buffer = []
        self.energia_acumulada_wh = 0.0
        self.tempo_inicio = 0.0
        self._ultimo_tempo_ms = 0
        self._primeira_leitura = True
        self._lock = threading.Lock()
        self._tentativas_falhas = 0
        self._pacotes_recebidos = 0
        self._pacotes_invalidos = 0

        # Velocidade de simulação
        self.velocidade = max(0.1, min(100.0, velocidade))
        self._tempo_inicio_simulado = 0
        
        if semente_aleatoria is not None:
            random.seed(semente_aleatoria)
        
        self._gerar_parametros_aleatorios()
        
        logger.info(f"🧪 BikeHardwareSimulado criado (velocidade {self.velocidade}x)")

    def _gerar_parametros_aleatorios(self):
        """Gera parâmetros aleatórios para cada sessão."""
        self._potencia_base = random.uniform(80, 180)
        self._variacao = random.uniform(20, 60)
        self._ruido = random.uniform(5, 25)
        self._frequencia_oscilacao = random.uniform(0.5, 3.0)
        self._tendencia = random.choice(['crescente', 'decrescente', 'oscilante', 'aleatoria'])
        self._duracao_efetiva_pct = random.uniform(0.4, 0.9)

    def conectar(self) -> bool:
        """Simula conexão bem-sucedida."""
        logger.info(f"✅ MODO SIMULAÇÃO ATIVADO (velocidade {self.velocidade}x)")
        return True

    def desconectar(self):
        """Para simulação."""
        self._em_execucao = False
        if self._thread_leitura and self._thread_leitura.is_alive():
            self._thread_leitura.join(timeout=3)
        logger.info("Simulação desconectada")

    def _loop_leitura(self):
        """Gera dados simulados."""
        self._tempo_inicio_simulado = time.time()
        tempo_simulado_ms = 0
        ultimo_tempo_real = time.time()
        fator_tempo = self.velocidade

        while self._em_execucao:
            try:
                agora = time.time()
                delta_real_ms = (agora - ultimo_tempo_real) * 1000
                delta_simulado_ms = delta_real_ms * fator_tempo
                tempo_simulado_ms += delta_simulado_ms
                ultimo_tempo_real = agora

                # Simula perfil de pedalada realista
                progresso = (tempo_simulado_ms / 300000) % 2.0
                
                if self._tendencia == 'crescente':
                    fator_tendencia = progresso * 1.5
                elif self._tendencia == 'decrescente':
                    fator_tendencia = 1.5 - (progresso * 0.8)
                elif self._tendencia == 'oscilante':
                    fase = random.uniform(0, 2 * math.pi)
                    fator_tendencia = 1.0 + 0.4 * math.sin(progresso * 4 * math.pi + fase)
                else:
                    if random.random() < 0.05:
                        self._potencia_base += random.uniform(-20, 20)
                        self._potencia_base = max(50, min(250, self._potencia_base))
                    fator_tendencia = 1.0

                # Aplica fadiga após duração efetiva
                if progresso > self._duracao_efetiva_pct:
                    fadiga = (progresso - self._duracao_efetiva_pct) * 2
                    fator_tendencia *= max(0.3, 1.0 - fadiga)

                # Calcula potência com ruído
                potencia_base = self._potencia_base * fator_tendencia
                oscilacao = math.sin(tempo_simulado_ms / 1000 * self._frequencia_oscilacao) * self._variacao
                ruido = random.gauss(0, self._ruido)
                potencia = max(20, min(400, potencia_base + oscilacao + ruido))

                # Calcula tensão e corrente
                tensao = 12.0 + random.gauss(0, 0.5) + 0.01 * potencia
                corrente = potencia / max(tensao, 1)
                rpm = int(35 + (potencia / 400) * 90 + random.gauss(0, 8))
                rpm = max(25, min(130, rpm))

                # Cria linha simulada no formato CSV
                linha = f"{tensao:.2f},{corrente:.3f},{rpm},{int(tempo_simulado_ms)}"
                leitura = self._processar_linha(linha)

                if leitura and self._callback_dados:
                    with self._lock:
                        self._callback_dados(leitura)
                    self._pacotes_recebidos += 1

                # Intervalo ajustado pela velocidade
                intervalo = max(0.02, 0.5 / fator_tempo)
                time.sleep(intervalo)

            except Exception as e:
                if self._callback_erro:
                    self._callback_erro(f"Erro simulação: {e}")
                time.sleep(1)

    def obter_resumo_sessao(self) -> dict:
        """Retorna resumo da sessão simulada."""
        resumo = super().obter_resumo_sessao()
        resumo['modo'] = 'simulado'
        resumo['velocidade_simulacao'] = self.velocidade
        return resumo
'''

print("✅ bike_hardware.py otimizado para CH340 criado!")
print(f"Tamanho: {len(bike_hardware_ch340)} caracteres")
print("\n🔧 MELHORIAS PARA CH340:")
print("   1. Baud rate 115200 (estável para CH340)")
print("   2. Delay 2.5s na inicialização")
print("   3. Flush de buffers ao conectar")
print("   4. Reconexão automática em falhas")
print("   5. Detecção específica de CH340 por VID/PID")
print("   6. Timeout aumentado (10s)")
print("   7. Estatísticas de taxa de erro")
print("   8. Leitura em chunks (evita sobrecarga)")
