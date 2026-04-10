#!/usr/bin/env python3
"""
main.py - Ponto de entrada do Sistema de Energia Escolar
Sistema completo para gestão de bicicletas geradoras de energia

Como executar:
    python main.py

Requisitos:
    - Python 3.7+
    - Nenhuma dependência externa necessária (usa biblioteca padrão)
"""

import sys

def verificar_python():
    """Verifica versão do Python."""
    if sys.version_info < (3, 7):
        print("Erro: Python 3.7 ou superior é necessário.")
        sys.exit(1)

def main():
    """Função principal."""
    verificar_python()
    
    # Importa aqui para garantir que todas as dependências estão OK
    from interface import TerminalInterface
    
    print("Iniciando Sistema de Energia Escolar...")
    print("Carregando módulos...", end=" ")
    
    try:
        app = TerminalInterface()
        print("OK!")
        print("\nBem-vindo ao Sistema de Gestão de Energia Sustentável! 🚴‍♂️⚡")
        app.executar()
    except Exception as e:
        print(f"\nErro ao iniciar sistema: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()