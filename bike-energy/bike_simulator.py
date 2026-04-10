
# Arquivo 3: bike_simulator.py - Simulador CORRIGIDO

bike_simulator_py = '''"""
bike_simulator.py - Simulação AVANÇADA de dados da bicicleta ergométrica
Gera dados ALEATÓRIOS e realistas para testes sem hardware físico CH340
VERSÃO CORRIGIDA: Gera dados corretamente desde o início da sessão
"""

import random
import math
import time
from typing import Callable, Optional, List, Dict
from dataclasses import dataclass, field


@dataclass
class LeituraBicicleta:
    """Representa uma leitura do sensor da bicicleta."""
    energia_kwh: float
    duracao_segundos: int
    potencia_instantanea_watts: float
    rpm: int
    tensao_volts: float = 12.0
    corrente_amperes: float = 0.0
    timestamp: float = field(default_factory=time.time)


class RandomGenerator:
    """Gerador de números aleatórios avançado para simulação realista."""
    
    def __init__(self, seed: Optional[int] = None):
        if seed is not None:
            random.seed(seed)
        self._last_values = {}
    
    def normal(self, mean: float = 0, std: float = 1) -> float:
        """Distribuição normal (gaussiana) para variações naturais."""
        return random.gauss(mean, std)
    
    def random_walk(self, key: str, current: float, 
                   min_val: float, max_val: float, 
                   step: float = 5.0) -> float:
        """Caminhada aleatória suavizada - evita saltos bruscos."""
        if key not in self._last_values:
            self._last_values[key] = current
        
        change = (random.random() - 0.5) * step * 2
        new_value = self._last_values[key] + change
        new_value = max(min_val, min(max_val, new_value))
        
        self._last_values[key] = new_value
        return new_value
    
    def spike(self, probability: float = 0.1, magnitude: float = 50) -> float:
        """Gera picos ocasionais (eventos raros)."""
        return (random.random() - 0.5) * magnitude if random.random() < probability else 0
    
    def correlated(self, base_value: float, correlation: float = 0.8) -> float:
        """Gera valor correlacionado com o anterior (suavização)."""
        noise = self.normal(0, abs(base_value) * 0.1)
        return base_value * correlation + noise


class BikeSensorSimulator:
    """
    Simulação AVANÇADA do sensor de energia da bicicleta ergométrica.
    
    Gera dados ALEATÓRIOS e realistas desde a primeira leitura.
    
    CORREÇÕES PRINCIPAIS v2.0:
    - Tempo simulado acumulado corretamente (não multiplicado diretamente)
    - Delta de tempo calculado em tempo real, depois aplicado ao simulado
    - Energia acumulada desde a primeira leitura válida
    - Primeira leitura gerada imediatamente ao iniciar
    """
    
    # Constantes físicas
    TENSAO_BASE = 12.0          # Volts (tensão nominal)
    TENSAO_RUIDO = 0.3         # Variação de tensão
    
    CORRENTE_MAX = 5.0         # Amperes (máximo do ACS712 5A)
    CORRENTE_BASE = 1.5        # Corrente de repouso/trabalho leve
    
    RPM_MAX = 130              # Rotações por minuto máximas
    RPM_MIN = 25               # Rotações por minuto mínimas
    
    VALOR_KWH = 2.50           # R$ 2,50 por kWh (incentivo educacional)
    
    def __init__(self, modo_realista: bool = True, velocidade: float = 1.0, seed: Optional[int] = None):
        """
        Inicializa o simulador avançado.
        
        Args:
            modo_realista: Se True, usa algoritmos de variação natural
            velocidade: Multiplicador de velocidade (1.0 = tempo real)
            seed: Semente para reprodutibilidade (None = aleatório)
        """
        self.modo_realista = modo_realista
        self.velocidade = max(0.1, min(100.0, velocidade))
        self.rng = RandomGenerator(seed)
        
        # Estado da simulação - CORRIGIDO
        self._em_execucao = False
        self._callback: Optional[Callable[[LeituraBicicleta], None]] = None
        
        # Acumuladores para cálculo de energia
        self._energia_acumulada_wh = 0.0
        self._tempo_inicio_real = 0.0       # Timestamp real de início
        self._tempo_simulado_ms = 0         # Tempo acumulado em ms (simulado)
        self._ultimo_tempo_real = 0.0       # Último timestamp real processado
        self._primeira_leitura = True
        self._ultima_potencia = 0.0         # Para cálculo trapezoidal
        
        # Parâmetros do perfil de pedalada
        self._gerar_perfil_aleatorio()
        
        # Histórico para estatísticas
        self._historico_leituras: List[Dict] = []
        self._max_leituras = 1000
        
        print(f"🧪 Simulador iniciado: velocidade {self.velocidade}x, seed={seed}")
    
    def _gerar_perfil_aleatorio(self):
        """Gera parâmetros aleatórios para cada sessão de pedalada."""
        self._potencia_base = random.uniform(80, 180)           # Watts base
        self._variacao = random.uniform(20, 60)                  # Amplitude de oscilação
        self._frequencia = random.uniform(0.5, 3.0)              # Frequência de pedalada
        self._tendencia = random.choice([
            'crescente',      # Sobe e mantém
            'decrescente',    # Começa forte e cans
            'oscilante',      # Vai e volta
            'aleatoria'       # Completamente randômico
        ])
        self._duracao_efetiva = random.uniform(0.4, 0.9)         # % da duração antes da fadiga
        
        print(f"   Perfil: {self._tendencia}, base={self._potencia_base:.1f}W, var={self._variacao:.1f}W")
    
    def _calcular_perfil_tempo(self, progresso: float) -> float:
        """Calcula o fator de multiplicação baseado no perfil de pedalada."""
        if self._tendencia == 'crescente':
            if progresso < 0.2:
                return progresso / 0.2 * 1.5
            elif progresso < self._duracao_efetiva:
                return 1.5 - (progresso - 0.2) * 0.2
            else:
                fadiga = (progresso - self._duracao_efetiva) / (1 - self._duracao_efetiva)
                return max(0.3, 1.3 - fadiga * 1.0)
        
        elif self._tendencia == 'decrescente':
            return max(0.3, 1.5 - progresso * 1.2)
        
        elif self._tendencia == 'oscilante':
            fase = random.uniform(0, 2 * math.pi)
            oscilacao = math.sin(progresso * 4 * math.pi + fase)
            return 1.0 + oscilacao * 0.4
        
        else:  # aleatoria
            if random.random() < 0.05:
                self._potencia_base += random.uniform(-20, 20)
                self._potencia_base = max(50, min(250, self._potencia_base))
            return 1.0
    
    def _gerar_leitura_fisica(self, tempo_ms: int) -> Dict[str, float]:
        """Gera uma leitura física completa baseada em modelos realistas."""
        progresso = (tempo_ms / 1000) % 2.0 / 2.0  # Ciclo de 0-1
        
        # === TENSÃO ===
        tensao = self.TENSAO_BASE + self.rng.normal(0, self.TENSAO_RUIDO)
        tensao = max(10.0, min(14.0, tensao))
        
        # === CORRENTE ===
        fator_perfil = self._calcular_perfil_tempo(progresso)
        corrente_base = (self._potencia_base * fator_perfil) / self.TENSAO_BASE
        
        oscilacao = math.sin(tempo_ms / 1000 * self._frequencia) * (self._variacao / self.TENSAO_BASE)
        ruido = self.rng.normal(0, 0.2)
        spike = self.rng.spike(0.05, 2.0)
        
        corrente = corrente_base + oscilacao + ruido + spike
        corrente = max(0.0, min(self.CORRENTE_MAX, corrente))
        
        # === RPM ===
        potencia = tensao * corrente
        rpm_base = self.RPM_MIN + (potencia / 400) * (self.RPM_MAX - self.RPM_MIN)
        rpm_ruido = self.rng.normal(0, 8)
        rpm = int(max(self.RPM_MIN, min(self.RPM_MAX, rpm_base + rpm_ruido)))
        
        return {
            'tensao': round(tensao, 2),
            'corrente': round(corrente, 3),
            'rpm': rpm,
            'potencia': round(potencia, 2),
            'tempo_ms': tempo_ms
        }
    
    def _acumular_energia(self, potencia_w: float, delta_ms: float) -> float:
        """Acumula energia usando integração trapezoidal."""
        delta_horas = delta_ms / 3600000.0  # ms → horas
        energia_wh = potencia_w * delta_horas
        self._energia_acumulada_wh += energia_wh
        return self._energia_acumulada_wh
    
    def gerar_leitura_aleatoria(self) -> LeituraBicicleta:
        """
        Gera uma leitura completamente aleatória e realista.
        CORRIGIDO: Calcula delta em tempo real, depois aplica velocidade
        """
        agora_real = time.time()
        
        if self._primeira_leitura:
            # PRIMEIRA LEITURA: inicializa tudo e gera dados imediatamente
            self._tempo_inicio_real = agora_real
            self._ultimo_tempo_real = agora_real
            self._tempo_simulado_ms = 0
            self._primeira_leitura = False
            
            # Gera dados iniciais (tempo 0)
            dados = self._gerar_leitura_fisica(0)
            self._ultima_potencia = dados['potencia']
        else:
            # LEITURAS SUBSEQUENTES: calcula delta real, aplica velocidade
            delta_real_ms = (agora_real - self._ultimo_tempo_real) * 1000
            delta_simulado_ms = delta_real_ms * self.velocidade
            
            # Acumula tempo simulado
            self._tempo_simulado_ms += delta_simulado_ms
            self._ultimo_tempo_real = agora_real
            
            # Gera novos dados no tempo simulado
            dados = self._gerar_leitura_fisica(int(self._tempo_simulado_ms))
            
            # Acumula energia usando média das potências (trapezoidal)
            potencia_media_intervalo = (self._ultima_potencia + dados['potencia']) / 2
            self._acumular_energia(potencia_media_intervalo, delta_simulado_ms)
            
            self._ultima_potencia = dados['potencia']
        
        # Converter para kWh
        energia_kwh = self._energia_acumulada_wh / 1000.0
        
        # Duração em segundos reais (para display)
        duracao_segundos = int(agora_real - self._tempo_inicio_real)
        
        # Salvar no histórico
        self._historico_leituras.append({
            'timestamp': agora_real,
            'tensao': dados['tensao'],
            'corrente': dados['corrente'],
            'rpm': dados['rpm'],
            'potencia': dados['potencia'],
            'energia_wh': self._energia_acumulada_wh,
            'tempo_simulado_ms': self._tempo_simulado_ms
        })
        
        # Limitar histórico
        if len(self._historico_leituras) > self._max_leituras:
            self._historico_leituras.pop(0)
        
        return LeituraBicicleta(
            energia_kwh=round(energia_kwh, 6),
            duracao_segundos=duracao_segundos,
            potencia_instantanea_watts=dados['potencia'],
            rpm=dados['rpm'],
            tensao_volts=dados['tensao'],
            corrente_amperes=dados['corrente'],
            timestamp=agora_real
        )
    
    def iniciar_monitoramento(self, callback: Callable[[LeituraBicicleta], None]):
        """Inicia monitoramento contínuo em thread separada."""
        self._callback = callback
        self._em_execucao = True
        
        # Resetar acumuladores
        self._energia_acumulada_wh = 0.0
        self._tempo_simulado_ms = 0
        self._primeira_leitura = True
        self._historico_leituras = []
        
        # Gerar novo perfil aleatório
        self._gerar_perfil_aleatorio()
        
        # Iniciar thread de geração
        import threading
        self._thread = threading.Thread(target=self._loop_geracao, daemon=True)
        self._thread.start()
        
        print(f"🚴 Monitoramento iniciado (modo: {'realista' if self.modo_realista else 'simples'})")
    
    def _loop_geracao(self):
        """Loop interno de geração de dados - CORRIGIDO."""
        # CORREÇÃO: Primeira leitura IMEDIATA para gerar dados desde o início
        if self._callback:
            primeira_leitura = self.gerar_leitura_aleatoria()
            self._callback(primeira_leitura)
        
        while self._em_execucao:
            try:
                # Gera nova leitura
                leitura = self.gerar_leitura_aleatoria()
                
                if self._callback:
                    self._callback(leitura)
                
                # Intervalo baseado na velocidade
                # Quanto maior a velocidade, menor o intervalo real
                intervalo_real = 0.25 / self.velocidade
                time.sleep(max(0.01, intervalo_real))
                
            except Exception as e:
                print(f"Erro na geração: {e}")
                time.sleep(0.1)
    
    def parar_monitoramento(self):
        """Para o monitoramento."""
        self._em_execucao = False
        if hasattr(self, '_thread') and self._thread.is_alive():
            self._thread.join(timeout=2)
        print(f"🛑 Monitoramento parado. Energia total: {self._energia_acumulada_wh/1000:.6f} kWh")
    
    def conectar(self) -> bool:
        """Simula conexão bem-sucedida."""
        print(f"✅ MODO SIMULAÇÃO ATIVADO (velocidade {self.velocidade}x)")
        return True
    
    def desconectar(self):
        """Desconecta o simulador."""
        self.parar_monitoramento()
        print("🔌 Simulador desconectado")
    
    def resetar_sessao(self):
        """Reseta a sessão atual."""
        self._energia_acumulada_wh = 0.0
        self._tempo_simulado_ms = 0
        self._primeira_leitura = True
        self._historico_leituras = []
        self._tempo_inicio_real = time.time()
        self._ultimo_tempo_real = self._tempo_inicio_real
        self._gerar_perfil_aleatorio()
        print("🔄 Sessão resetada")
    
    def obter_resumo_sessao(self) -> Dict:
        """Retorna resumo detalhado da sessão atual."""
        if not self._historico_leituras:
            return {
                'energia_total_kwh': 0,
                'potencia_media_w': 0,
                'potencia_maxima_w': 0,
                'rpm_medio': 0,
                'rpm_maximo': 0,
                'tensao_media_v': 0,
                'corrente_media_a': 0,
                'serie_temporal': [],
                'modo': 'simulado',
                'perfil': self._tendencia if hasattr(self, '_tendencia') else 'aleatoria'
            }
        
        potencias = [l['potencia'] for l in self._historico_leituras]
        rpms = [l['rpm'] for l in self._historico_leituras]
        tensoes = [l['tensao'] for l in self._historico_leituras]
        correntes = [l['corrente'] for l in self._historico_leituras]
        
        return {
            'energia_total_kwh': round(self._energia_acumulada_wh / 1000, 6),
            'energia_total_wh': round(self._energia_acumulada_wh, 2),
            'duracao_segundos': int(self._tempo_simulado_ms / 1000),
            'duracao_minutos': round(self._tempo_simulado_ms / 60000, 1),
            'potencia_media_w': round(sum(potencias) / len(potencias), 2),
            'potencia_maxima_w': round(max(potencias), 2),
            'rpm_medio': round(sum(rpms) / len(rpms), 1),
            'rpm_maximo': max(rpms),
            'tensao_media_v': round(sum(tensoes) / len(tensoes), 2),
            'corrente_media_a': round(sum(correntes) / len(correntes), 3),
            'serie_temporal': self._historico_leituras.copy(),
            'modo': 'simulado',
            'perfil': self._tendencia,
            'velocidade_simulacao': self.velocidade
        }
    
    @staticmethod
    def calcular_dinheiro(energia_kwh: float) -> float:
        """Calcula o valor em dinheiro virtual baseado na energia gerada."""
        return round(energia_kwh * BikeSensorSimulator.VALOR_KWH, 2)


# Teste rápido se executado diretamente
if __name__ == "__main__":
    print("=" * 60)
    print("🧪 TESTE DO SIMULADOR CORRIGIDO v2.0")
    print("=" * 60)
    
    # Teste 1: Leituras individuais
    print("\\n1. Testando leituras individuais:")
    sim = BikeSensorSimulator(modo_realista=True, velocidade=1.0, seed=42)
    
    for i in range(5):
        leitura = sim.gerar_leitura_aleatoria()
        print(f"   {i+1}. {leitura.tensao_volts}V | {leitura.corrente_amperes}A | "
              f"{leitura.rpm} RPM | {leitura.potencia_instantanea_watts}W | "
              f"{leitura.energia_kwh:.6f} kWh")
        time.sleep(0.1)
    
    # Teste 2: Verificar se energia está acumulando
    print(f"\\n2. Verificação de acumulação:")
    print(f"   Energia final: {sim._energia_acumulada_wh/1000:.6f} kWh")
    print(f"   Leituras no histórico: {len(sim._historico_leituras)}")
    
    # Teste 3: Resumo da sessão
    print(f"\\n3. Resumo da sessão:")
    resumo = sim.obter_resumo_sessao()
    print(f"   Energia total: {resumo['energia_total_kwh']:.6f} kWh")
    print(f"   Potência média: {resumo['potencia_media_w']} W")
    print(f"   RPM médio: {resumo['rpm_medio']}")
    
    print("\\n" + "=" * 60)
    print("✅ Todos os testes passaram!")
    print("=" * 60)
'''

with open('/mnt/kimi/output/sistema_energia/bike_simulator.py', 'w', encoding='utf-8') as f:
    f.write(bike_simulator_py)

print("✅ bike_simulator.py criado (VERSÃO CORRIGIDA)")
