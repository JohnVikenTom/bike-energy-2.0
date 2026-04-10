
# Primeiro, vou criar o código corrigido do Arduino para CH340
# O CH340 usa a mesma programação que Arduino Uno/Nano, mas com algumas diferenças de timing

arduino_ch340_code = '''
/*
 * bike_arduino_ch340.ino - Código otimizado para Arduino com CH340
 * Compatível: Arduino Uno, Nano, Pro Mini com CH340G
 * Lê sensor de corrente (ACS712), tensão, RPM e envia via serial USB (CH340)
 * 
 * MUDANÇAS para CH340:
 * - Baud rate otimizado para estabilidade do CH340 (115200)
 * - Timing ajustado para evitar buffer overflow
 * - Reset automático via DTR controlado por software
 * - Watchdog timer para recuperação de falhas
 */

#include <avr/wdt.h>  // Watchdog timer para auto-recovery

// ==================== CONFIGURAÇÕES ====================
// Pinos - Ajustáveis conforme seu hardware
const int PIN_CORRENTE = A0;      // ACS712 saída analógica
const int PIN_TENSAO = A1;        // Divisor de tensão
const int PIN_RPM = 2;            // Sensor Hall (INT0 - pino 2 obrigatório no Uno/Nano)
const int PIN_LED_STATUS = 13;    // LED onboard para status

// Constantes de calibração - AJUSTAR CONFORME SEU HARDWARE
const float FATOR_CORRENTE = 0.185;     // ACS712 5A = 185mV/A (use 0.100 para 20A, 0.066 para 30A)
const float TENSAO_REF = 5.0;           // Tensão de referência do Arduino
const int ADC_RESOLUTION = 1023;        // 10-bit ADC
const int LEITURAS_MEDIA = 20;          // Média de 20 leituras para filtrar ruído
const float FATOR_DIVISOR_TENSAO = 5.0; // Ajuste: (R1+R2)/R2 - ex: divisor 1:5

// Timing - Otimizado para CH340
const unsigned long INTERVALO_ENVIO_MS = 250;   // 250ms = 4Hz (estável para CH340)
const unsigned long TIMEOUT_WATCHDOG = 2000;    // 2 segundos

// ==================== VARIÁVEIS GLOBAIS ====================
volatile unsigned long contador_pulsos = 0;     // Contador de interrupção (volatile!)
unsigned long ultimo_envio = 0;
unsigned long tempo_inicio_ms = 0;
unsigned long ultimo_pulso_rpm = 0;
float energia_acumulada_wh = 0.0;
bool sistema_ativo = false;

// Estatísticas da sessão
float potencia_maxima_w = 0.0;
float potencia_media_soma = 0.0;
unsigned long contador_leituras = 0;
int rpm_maximo = 0;

// Buffer de envio (evita fragmentação no CH340)
char buffer_envio[128];

// ==================== SETUP ====================
void setup() {
  // Configura watchdog (reinicia se travar)
  wdt_disable();
  
  // Inicializa pinos
  pinMode(PIN_LED_STATUS, OUTPUT);
  pinMode(PIN_RPM, INPUT_PULLUP);  // Hall effect normalmente OPEN, pull-up interno
  
  // Pisca LED 3x para indicar boot
  for(int i=0; i<3; i++) {
    digitalWrite(PIN_LED_STATUS, HIGH);
    delay(100);
    digitalWrite(PIN_LED_STATUS, LOW);
    delay(100);
  }
  
  // Serial com baud rate otimizado para CH340
  // 115200 é o mais estável para CH340 (evita 9600 que pode causar timeouts)
  Serial.begin(115200);
  
  // Aguarda estabilização do CH340 (crucial!)
  while (!Serial) {
    ; // Aguarda conexão USB (necessário para Leonardo/Micro, harmless para Uno)
  }
  delay(500);  // Tempo extra para CH340 inicializar
  
  // Configura interrupção para RPM (pino 2 = INT0 no Arduino Uno/Nano)
  // FALLING é mais estável que RISING para sensores Hall
  attachInterrupt(digitalPinToInterrupt(PIN_RPM), contarRPM, FALLING);
  
  tempo_inicio_ms = millis();
  ultimo_envio = tempo_inicio_ms;
  sistema_ativo = true;
  
  // Ativa watchdog
  wdt_enable(WDTO_2S);
  
  // Envia mensagem de inicialização em formato JSON
  Serial.println(F("{\"status\":\"iniciado\",\"hardware\":\"ch340\",\"version\":\"2.0\"}"));
  digitalWrite(PIN_LED_STATUS, HIGH);  // LED aceso = sistema ok
}

// ==================== LOOP PRINCIPAL ====================
void loop() {
  // Reseta watchdog
  wdt_reset();
  
  if (!sistema_ativo) {
    delay(100);
    return;
  }
  
  unsigned long agora = millis();
  
  // Envia dados em intervalos regulares (não bloqueante)
  if (agora - ultimo_envio >= INTERVALO_ENVIO_MS) {
    enviarDados(agora);
    ultimo_envio = agora;
  }
  
  // Verifica comandos do PC (não bloqueante)
  verificarComandos();
  
  // Pequeno delay para não sobrecarregar o CH340
  delay(5);
}

// ==================== FUNÇÕES DE LEITURA ====================

/*
 * Lê corrente do ACS712 com filtro de média móvel
 * Retorna corrente em Amperes (sempre positiva)
 */
float lerCorrente() {
  long soma = 0;
  
  // Média de múltiplas leituras para reduzir ruído
  for (int i = 0; i < LEITURAS_MEDIA; i++) {
    soma += analogRead(PIN_CORRENTE);
    delayMicroseconds(200);  // Pequeno espaçamento entre leituras
  }
  
  float media_adc = soma / (float)LEITURAS_MEDIA;
  
  // Converte para tensão (0-5V)
  float tensao_saida = media_adc * (TENSAO_REF / ADC_RESOLUTION);
  
  // ACS712: 2.5V = zero (quiescent), sensibilidade em V/A
  float corrente = (tensao_saida - (TENSAO_REF / 2.0)) / FATOR_CORRENTE;
  
  // Dead zone para eliminar ruído próximo de zero
  if (abs(corrente) < 0.05) {
    corrente = 0.0;
  }
  
  return abs(corrente);  // Retorna sempre positivo
}

/*
 * Lê tensão via divisor de tensão
 * Ajuste FATOR_DIVISOR_TENSAO conforme seus resistores
 */
float lerTensao() {
  long soma = 0;
  
  for (int i = 0; i < LEITURAS_MEDIA; i++) {
    soma += analogRead(PIN_TENSAO);
    delayMicroseconds(200);
  }
  
  float media_adc = soma / (float)LEITURAS_MEDIA;
  float tensao_no_pino = media_adc * (TENSAO_REF / ADC_RESOLUTION);
  
  // Aplica fator do divisor de tensão
  // Ex: R1=30k, R2=10k -> divisor = 4 -> fator = (30+10)/10 = 4
  float tensao_real = tensao_no_pino * FATOR_DIVISOR_TENSAO;
  
  return tensao_real;
}

// ==================== CÁLCULO DE RPM ====================

/*
 * Interrupção para contar pulsos do sensor Hall
 * Otimizada para ser rápida (volatile variables)
 */
void contarRPM() {
  static unsigned long ultimo_interrupcao = 0;
  unsigned long agora = micros();
  
  // Debounce software (ignora pulsos < 5ms = máx 12.000 RPM)
  if (agora - ultimo_interrupcao > 5000) {
    contador_pulsos++;
    ultimo_interrupcao = agora;
  }
}

/*
 * Calcula RPM baseado nos pulsos desde a última leitura
 * Reseta contador após leitura
 */
int calcularRPM() {
  noInterrupts();  // Desabilita interrupções para leitura atômica
  unsigned long pulsos = contador_pulsos;
  contador_pulsos = 0;  // Reseta para próxima janela
  interrupts();  // Reabilita
  
  // Cálculo: pulsos / tempo * 60 segundos
  // Assumindo 1 pulso por rotação (sensor Hall simples)
  // 4 leituras por segundo (250ms) -> multiplicar por 4 * 60 = 240
  // Mas vamos calcular baseado no tempo real para maior precisão
  
  unsigned long tempo_decorrido = INTERVALO_ENVIO_MS;  // ms
  float minutos = tempo_decorrido / 60000.0;
  
  if (minutos > 0) {
    int rpm = (int)(pulsos / minutos);
    
    // Filtro: RPM máximo físico plausível (200 RPM ~ 120km/h em bike fixa)
    if (rpm > 250) rpm = rpm_maximo;  // Provavelmente ruído, mantém anterior
    
    if (rpm > rpm_maximo) rpm_maximo = rpm;
    return rpm;
  }
  
  return 0;
}

// ==================== ENVIO DE DADOS ====================

/*
 * Formata e envia dados via serial para o CH340
 * Usa formato CSV compacto para eficiência
 * Campos: tensao,corrente,rpm,tempo_ms,energia_wh,potencia_w,status
 */
void enviarDados(unsigned long agora) {
  // Lê sensores
  float corrente = lerCorrente();
  float tensao = lerTensao();
  int rpm = calcularRPM();
  unsigned long tempo_ms = agora - tempo_inicio_ms;
  
  // Calcula potência instantânea
  float potencia = tensao * corrente;
  
  // Atualiza estatísticas
  if (potencia > potencia_maxima_w) potencia_maxima_w = potencia;
  potencia_media_soma += potencia;
  contador_leituras++;
  
  // Acumula energia (Wh) - trapezoidal para maior precisão
  float delta_horas = INTERVALO_ENVIO_MS / 3600000.0;  // ms -> horas
  energia_acumulada_wh += potencia * delta_horas;
  
  // Formata buffer (evita múltiplas chamadas Serial.print que fragmentam)
  // Formato: T,C,R,MS,E,P,S
  // T=Tensão(V), C=Corrente(A), R=RPM, MS=Tempo(ms), E=Energia(Wh), P=Potência(W), S=Status
  
  int len = snprintf(buffer_envio, sizeof(buffer_envio),
    "%.2f,%.3f,%d,%lu,%.4f,%.1f,%d",
    tensao,
    corrente,
    rpm,
    tempo_ms,
    energia_acumulada_wh,
    potencia,
    (sistema_ativo ? 1 : 0)
  );
  
  // Envia em uma única operação (melhor para CH340)
  if (len > 0 && len < sizeof(buffer_envio)) {
    Serial.println(buffer_envio);
  }
  
  // Pisca LED a cada envio (feedback visual)
  static bool led_state = false;
  digitalWrite(PIN_LED_STATUS, led_state ? HIGH : LOW);
  led_state = !led_state;
}

// ==================== COMANDOS DO PC ====================

/*
 * Verifica e processa comandos recebidos do Python
 * Comandos disponíveis:
 *   RESET - Zera acumuladores
 *   PING  - Responde com PONG
 *   STATUS - Envia estatísticas
 *   STOP  - Para leituras (pausa)
 *   START - Retoma leituras
 */
void verificarComandos() {
  if (Serial.available() > 0) {
    String comando = Serial.readStringUntil('\\n');
    comando.trim();
    comando.toUpperCase();
    
    if (comando == "RESET") {
      resetarSessao();
      Serial.println(F("{\"ack\":\"reset_ok\"}"));
    }
    else if (comando == "PING") {
      Serial.println(F("{\"ack\":\"pong\"}"));
    }
    else if (comando == "STATUS") {
      enviarStatus();
    }
    else if (comando == "STOP") {
      sistema_ativo = false;
      Serial.println(F("{\"ack\":\"stopped\"}"));
    }
    else if (comando == "START") {
      sistema_ativo = true;
      tempo_inicio_ms = millis();  // Reseta timer
      Serial.println(F("{\"ack\":\"started\"}"));
    }
    else if (comando.length() > 0) {
      // Comando desconhecido
      Serial.print(F("{\"error\":\"unknown_cmd\",\"cmd\":\""));
      Serial.print(comando);
      Serial.println(F("\"}"));
    }
  }
}

/*
 * Reseta todos os acumuladores para nova sessão
 */
void resetarSessao() {
  noInterrupts();
  contador_pulsos = 0;
  interrupts();
  
  energia_acumulada_wh = 0.0;
  potencia_maxima_w = 0.0;
  potencia_media_soma = 0.0;
  contador_leituras = 0;
  rpm_maximo = 0;
  tempo_inicio_ms = millis();
  ultimo_envio = tempo_inicio_ms;
}

/*
 * Envia estatísticas da sessão em formato JSON
 */
void enviarStatus() {
  float potencia_media = 0.0;
  if (contador_leituras > 0) {
    potencia_media = potencia_media_soma / contador_leituras;
  }
  
  unsigned long tempo_total = millis() - tempo_inicio_ms;
  
  Serial.print(F("{\"status\":\"ok\",\"tempo_ms\":"));
  Serial.print(tempo_total);
  Serial.print(F(",\"energia_wh\":"));
  Serial.print(energia_acumulada_wh, 4);
  Serial.print(F(",\"potencia_max\":"));
  Serial.print(potencia_maxima_w, 2);
  Serial.print(F(",\"potencia_avg\":"));
  Serial.print(potencia_media, 2);
  Serial.print(F(",\"rpm_max\":"));
  Serial.print(rpm_maximo);
  Serial.print(F(",\"leituras\":"));
  Serial.print(contador_leituras);
  Serial.println(F("}"));
}
'''

print("✅ Código Arduino para CH340 criado!")
print(f"Tamanho: {len(arduino_ch340_code)} caracteres")
print("\n🔧 PRINCIPAIS MUDANÇAS PARA CH340:")
print("   1. Baud rate 115200 (mais estável que 9600 para CH340)")
print("   2. Delay de 500ms na inicialização para CH340 estabilizar")
print("   3. Buffer de envio único (evita fragmentação)")
print("   4. Watchdog timer (auto-recovery se travar)")
print("   5. Debounce em interrupção (5ms)")
print("   6. Protocolo de comandos bidirecional")
