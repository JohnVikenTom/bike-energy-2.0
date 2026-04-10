
# Script de teste e diagnóstico do CH340

script_teste_ch340 = '''
#!/usr/bin/env python3
"""
teste_ch340.py - Script de diagnóstico para CH340
Testa conexão, comunicação bidirecional e estabilidade.

Como usar:
    python teste_ch340.py [porta]
    
Exemplos:
    python teste_ch340.py           # Auto-detectar
    python teste_ch340.py COM3      # Windows
    python teste_ch340.py /dev/ttyUSB0  # Linux
    python teste_ch340.py /dev/cu.wchusbserial*  # macOS
"""

import sys
import time
import serial
import serial.tools.list_ports
from datetime import datetime


def listar_portas():
    """Lista todas as portas com destaque para CH340."""
    print("\\n🔍 Portas seriais disponíveis:")
    print("-" * 60)
    
    portas_ch340 = []
    
    for porta in serial.tools.list_ports.comports():
        is_ch340 = 'CH340' in porta.description.upper() or 'CH341' in porta.description.upper()
        marker = "🔧 CH340 >>>" if is_ch340 else "     "
        
        print(f"{marker} {porta.device}")
        print(f"     Descrição: {porta.description}")
        print(f"     HWID: {porta.hwid}")
        if porta.vid and porta.pid:
            print(f"     VID:PID: {porta.vid:04X}:{porta.pid:04X}")
        print()
        
        if is_ch340:
            portas_ch340.append(porta.device)
    
    return portas_ch340


def testar_porta(porta, baudrate=115200, duracao=10):
    """
    Testa uma porta serial com CH340.
    Envia PINGs e aguarda PONGs.
    """
    print(f"\\n🧪 Testando {porta} @ {baudrate}bps...")
    print("-" * 60)
    
    try:
        # Abre conexão
        ser = serial.Serial(
            port=porta,
            baudrate=baudrate,
            timeout=2.0,
            write_timeout=2.0,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE
        )
        
        print(f"✅ Porta aberta: {ser.name}")
        print(f"   Baudrate: {ser.baudrate}")
        print(f"   Timeout: {ser.timeout}s")
        
        # Aguarda estabilização (CRÍTICO para CH340)
        print("\\n⏱️  Aguardando 2.5s para estabilização do CH340...")
        time.sleep(2.5)
        
        # Limpa buffers
        ser.reset_input_buffer()
        ser.reset_output_buffer()
        
        # Teste de comunicação
        print(f"\\n📡 Testando comunicação por {duracao} segundos...")
        print("   Enviando PINGs a cada 500ms...")
        
        pings_enviados = 0
        pongs_recebidos = 0
        timeouts = 0
        erros = 0
        latencias = []
        
        inicio_teste = time.time()
        
        while time.time() - inicio_teste < duracao:
            # Envia PING
            try:
                t0 = time.time()
                ser.write(b"PING\\n")
                pings_enviados += 1
                
                # Aguarda resposta com timeout
                resposta = ser.readline().decode('utf-8', errors='ignore').strip()
                t1 = time.time()
                
                if resposta:
                    latencia = (t1 - t0) * 1000  # ms
                    latencias.append(latencia)
                    
                    if 'pong' in resposta.lower() or 'ack' in resposta.lower():
                        pongs_recebidos += 1
                        print(f"   ✓ PONG recebido em {latencia:.1f}ms")
                    else:
                        print(f"   ⚠ Resposta inesperada: {resposta[:50]}")
                else:
                    timeouts += 1
                    print(f"   ✗ Timeout (sem resposta)")
                    
            except Exception as e:
                erros += 1
                print(f"   ✗ Erro: {e}")
            
            time.sleep(0.5)
        
        # Estatísticas
        print("\\n📊 ESTATÍSTICAS:")
        print("-" * 60)
        print(f"   PINGs enviados:     {pings_enviados}")
        print(f"   PONGs recebidos:    {pongs_recebidos}")
        print(f"   Timeouts:           {timeouts}")
        print(f"   Erros:              {erros}")
        
        if pings_enviados > 0:
            taxa_sucesso = (pongs_recebidos / pings_enviados) * 100
            print(f"   Taxa de sucesso:    {taxa_sucesso:.1f}%")
        
        if latencias:
            latencia_media = sum(latencias) / len(latencias)
            latencia_min = min(latencias)
            latencia_max = max(latencias)
            print(f"\\n   Latência média:     {latencia_media:.1f}ms")
            print(f"   Latência mínima:    {latencia_min:.1f}ms")
            print(f"   Latência máxima:    {latencia_max:.1f}ms")
        
        # Verifica bytes pendentes
        pendentes = ser.in_waiting
        if pendentes > 0:
            print(f"\\n   ⚠ Bytes pendentes no buffer: {pendentes}")
            # Lê e descarta
            ser.read(pendentes)
        
        ser.close()
        
        # Avaliação final
        print("\\n" + "=" * 60)
        if pongs_recebidos > 0:
            if taxa_sucesso >= 90:
                print("🎉 EXCELENTE: CH340 funcionando perfeitamente!")
            elif taxa_sucesso >= 70:
                print("✅ BOM: CH340 funcionando com algumas perdas")
            else:
                print("⚠️  PROBLEMA: Taxa de sucesso baixa, verifique:")
                print("    • Cabo USB (use curto e de qualidade)")
                print("    • Alimentação do Arduino")
                print("    • Interferência elétrica")
        else:
            print("❌ FALHA: Nenhuma resposta do CH340")
            print("   Verifique:")
            print("   • Arduino está ligado?")
            print("   • Sketch correto está carregado?")
            print("   • Baud rate coincide (115200)?")
            print("   • Drivers CH340 instalados?")
        print("=" * 60)
        
        return pongs_recebidos > 0
        
    except serial.SerialException as e:
        print(f"\\n❌ Erro serial: {e}")
        print("   Possíveis causas:")
        print("   • Porta em uso por outro programa")
        print("   • Porta não existe")
        print("   • Permissões insuficientes (tente sudo no Linux)")
        return False
    except Exception as e:
        print(f"\\n❌ Erro inesperado: {e}")
        return False


def monitorar_porta(porta, baudrate=115200):
    """
    Monitora porta continuamente, mostrando dados recebidos.
    Útil para debugar protocolo.
    """
    print(f"\\n👁️  MONITOR: {porta} @ {baudrate}bps")
    print("   Pressione Ctrl+C para parar")
    print("-" * 60)
    
    try:
        ser = serial.Serial(porta, baudrate, timeout=0.1)
        time.sleep(2)  # Aguarda CH340
        ser.reset_input_buffer()
        
        while True:
            if ser.in_waiting > 0:
                try:
                    linha = ser.readline().decode('utf-8', errors='ignore').strip()
                    if linha:
                        timestamp = datetime.now().strftime('%H:%M:%S.%f')[:-3]
                        print(f"[{timestamp}] {linha[:80]}")
                except:
                    pass
            time.sleep(0.01)
            
    except KeyboardInterrupt:
        print("\\n\\n🛑 Monitor encerrado")
        ser.close()
    except Exception as e:
        print(f"\\n❌ Erro: {e}")


def main():
    print("""
╔══════════════════════════════════════════════════════════════╗
║           🔧 TESTE DE DIAGNÓSTICO CH340 v2.0                 ║
║              Sistema de Energia Escolar                      ║
╚══════════════════════════════════════════════════════════════╝
    """)
    
    # Lista portas
    portas_ch340 = listar_portas()
    
    # Determina porta a testar
    if len(sys.argv) > 1:
        porta_teste = sys.argv[1]
    elif portas_ch340:
        porta_teste = portas_ch340[0]
        print(f"\\n🎯 CH340 detectado automaticamente: {porta_teste}")
    else:
        portas = list(serial.tools.list_ports.comports())
        if not portas:
            print("\\n❌ Nenhuma porta serial encontrada!")
            sys.exit(1)
        porta_teste = portas[0].device
        print(f"\\n⚠️  Nenhum CH340 encontrado, usando primeira porta: {porta_teste}")
    
    # Menu
    print("\\n" + "=" * 60)
    print("OPÇÕES:")
    print("   1. Teste rápido (10 segundos)")
    print("   2. Teste longo (60 segundos)")
    print("   3. Monitorar porta (ver dados brutos)")
    print("   4. Sair")
    print("=" * 60)
    
    try:
        opcao = input("\\nEscolha (1-4): ").strip()
    except KeyboardInterrupt:
        print("\\n\\n👋 Saindo...")
        sys.exit(0)
    
    if opcao == '1':
        sucesso = testar_porta(porta_teste, duracao=10)
        sys.exit(0 if sucesso else 1)
    elif opcao == '2':
        sucesso = testar_porta(porta_teste, duracao=60)
        sys.exit(0 if sucesso else 1)
    elif opcao == '3':
        monitorar_porta(porta_teste)
    else:
        print("👋 Saindo...")
        sys.exit(0)


if __name__ == '__main__':
    main()
'''

print("✅ teste_ch340.py criado!")
print(f"Tamanho: {len(script_teste_ch340)} caracteres")
