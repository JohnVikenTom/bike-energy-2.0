"""
interface.py - Interface de linha de comando (CLI) para o sistema
VERSÃO CORRIGIDA: Remove duplicação com business.py, adiciona TerminalInterface
"""

import os
import sys
import time
from typing import Optional
from getpass import getpass

from database import DatabaseManager, db
from business import AlunoService, SessaoService, EstatisticasService
from models import Aluno, SessaoEnergia, EstatisticasAluno


class TerminalInterface:
    """Interface de terminal para interação com o sistema."""

    def __init__(self):
        self.db = DatabaseManager()
        self.aluno_service = AlunoService(self.db)
        self.sessao_service: Optional[SessaoService] = None
        self.estatisticas_service = EstatisticasService(self.db)
        self.aluno_atual: Optional[Aluno] = None

    def limpar_tela(self):
        """Limpa a tela do terminal."""
        os.system('cls' if os.name == 'nt' else 'clear')

    def mostrar_cabecalho(self, titulo: str):
        """Mostra cabeçalho formatado."""
        print("=" * 50)
        print(f"🚴‍♂️  {titulo}")
        print("=" * 50)

    def pausar(self):
        """Pausa esperando input do usuário."""
        input("\nPressione ENTER para continuar...")

    def menu_principal(self) -> str:
        """Mostra menu principal."""
        self.limpar_tela()
        self.mostrar_cabecalho("Sistema de Energia Escolar")

        if self.aluno_atual:
            print(f"\n👤 Logado como: {self.aluno_atual.nome} ({self.aluno_atual.ra})")
            print(f"⚡ Total: {self.estatisticas_service.estatisticas_aluno(self.aluno_atual.ra).total_kwh:.4f} kWh\n")

        print("1. 🔐 Login")
        print("2. 📝 Cadastrar novo aluno")
        print("3. ⚡ Iniciar sessão de pedalada")
        print("4. 📊 Ver minhas estatísticas")
        print("5. 🏆 Ver ranking")
        print("6. 🌍 Estatísticas da escola")
        print("0. 🚪 Sair")

        return input("\nEscolha: ").strip()

    def tela_login(self):
        """Tela de login."""
        self.limpar_tela()
        self.mostrar_cabecalho("Login")

        ra = input("RA: ").strip().upper()
        senha = getpass("Senha: ")

        aluno = self.aluno_service.autenticar(ra, senha)

        if aluno:
            self.aluno_atual = aluno
            print(f"\n✅ Bem-vindo, {aluno.nome}!")
        else:
            print("\n❌ RA ou senha incorretos!")

        self.pausar()

    def tela_cadastro(self):
        """Tela de cadastro."""
        self.limpar_tela()
        self.mostrar_cabecalho("Cadastro de Novo Aluno")

        ra = input("RA: ").strip().upper()
        nome = input("Nome completo: ").strip()
        turma = input("Turma: ").strip().upper()
        senha = getpass("Senha (mín 4 caracteres): ")
        senha2 = getpass("Confirme a senha: ")

        if senha != senha2:
            print("\n❌ Senhas não coincidem!")
            self.pausar()
            return

        sucesso, msg = self.aluno_service.cadastrar(ra, nome, turma, senha)

        if sucesso:
            print(f"\n✅ {msg}")
            print("Faça login para continuar.")
        else:
            print(f"\n❌ {msg}")

        self.pausar()

    def tela_pedalada(self):
        """Tela de pedalada com simulação."""
        if not self.aluno_atual:
            print("\n❌ Faça login primeiro!")
            self.pausar()
            return

        self.limpar_tela()
        self.mostrar_cabecalho("Nova Sessão de Pedalada")

        print("\nEscolha o modo:")
        print("1. 💻 Simulação (teste)")
        print("2. 🔌 Hardware real")

        modo = input("\nEscolha: ").strip()

        usar_simulador = (modo != "2")

        if usar_simulador:
            vel = input("Velocidade da simulação (1-10, padrão=1): ").strip()
            try:
                velocidade = float(vel) if vel else 1.0
            except:
                velocidade = 1.0
        else:
            velocidade = 1.0

        duracao = input("Duração em minutos (padrão=5): ").strip()
        try:
            duracao_min = int(duracao) if duracao else 5
        except:
            duracao_min = 5

        print(f"\n🚴 Iniciando sessão de {duracao_min} minutos...")
        print("Pressione CTRL+C para parar antecipadamente\n")

        # Criar serviço
        self.sessao_service = SessaoService(
            database=self.db,
            usar_simulador=usar_simulador,
            velocidade_simulacao=velocidade
        )

        if not self.sessao_service.conectar_hardware():
            print("❌ Falha ao conectar hardware!")
            self.pausar()
            return

        # Callback simples
        def mostrar_progresso(leitura):
            print(f"\r⏱️  {leitura.duracao_segundos//60:02d}:{leitura.duracao_segundos%60:02d} | "
                  f"⚡ {leitura.energia_kwh:.6f} kWh | "
                  f"🔌 {leitura.potencia_instantanea_watts:.1f} W | "
                  f"🔄 {leitura.rpm} RPM", end="", flush=True)

        try:
            if self.sessao_service.iniciar_sessao(
                self.aluno_atual.ra,
                callback_progresso=mostrar_progresso,
                duracao_minutos=duracao_min
            ):
                # Aguardar até o tempo ou interrupção
                input("\n\nPressione ENTER quando terminar...")
            else:
                print("\n❌ Erro ao iniciar sessão!")

        except KeyboardInterrupt:
            print("\n\n⏹️  Interrompido pelo usuário")

        finally:
            print("\n\n🛑 Parando sessão...")
            sucesso, msg, sessao, eh_simulacao = self.sessao_service.parar_sessao()
            self.sessao_service.desconectar()

            print(f"\n{'='*50}")
            print(msg)
            print(f"{'='*50}")

            self.pausar()

    def tela_minhas_estatisticas(self):
        """Mostra estatísticas do aluno logado."""
        if not self.aluno_atual:
            print("\n❌ Faça login primeiro!")
            self.pausar()
            return

        self.limpar_tela()
        self.mostrar_cabecalho("Minhas Estatísticas")

        stats = self.estatisticas_service.estatisticas_aluno(self.aluno_atual.ra)

        if stats:
            print(f"\n👤 {stats.nome}")
            print(f"🏫 Turma: {stats.turma}")
            print(f"\n⚡ Energia total: {stats.total_kwh:.4f} kWh")
            print(f"📊 Média por sessão: {stats.media_kwh:.4f} kWh")
            print(f"🏆 Recorde: {stats.max_kwh:.4f} kWh")
            print(f"🚴 Sessões: {stats.total_sessoes}")
            print(f"💰 Eco-Coins: R$ {stats.total_dinheiro:.2f}")
            print(f"\n🌱 CO₂ evitado: {stats.economia_co2:.2f} kg")
        else:
            print("\n📭 Nenhuma estatística disponível.")

        self.pausar()

    def tela_ranking(self):
        """Mostra ranking."""
        self.limpar_tela()
        self.mostrar_cabecalho("Ranking Geral")

        ranking = self.estatisticas_service.ranking_geral(10)

        if not ranking:
            print("\n📭 Ninguém pedalou ainda!")
        else:
            print(f"\n{'Pos':<4} {'Nome':<20} {'Turma':<8} {'kWh':>10} {'R$':>8}")
            print("-" * 55)

            for i, aluno in enumerate(ranking, 1):
                medalha = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                print(f"{medalha:<4} {aluno['nome'][:18]:<20} {aluno['turma']:<8} "
                      f"{aluno['total_kwh']:>10.4f} {aluno['total_dinheiro']:>8.2f}")

        self.pausar()

    def tela_estatisticas_gerais(self):
        """Mostra estatísticas da escola."""
        self.limpar_tela()
        self.mostrar_cabecalho("Impacto da Escola")

        stats = self.estatisticas_service.estatisticas_gerais()

        print(f"\n⚡ Energia total: {stats.total_geral_kwh:.4f} kWh")
        print(f"👥 Alunos ativos: {stats.total_alunos_ativos}")
        print(f"🚴 Total de sessões: {stats.total_sessoes}")
        print(f"📊 Média por sessão: {stats.media_geral_kwh:.4f} kWh")
        print(f"\n🌱 CO₂ evitado: {stats.co2_evitado:.2f} kg")
        print(f"🌳 Árvores equivalentes: {stats.arvores_equivalentes:.1f}")
        print(f"\n🏆 Campeão: {stats.top_aluno_nome} ({stats.top_aluno_energia:.4f} kWh)")

        self.pausar()

    def executar(self):
        """Loop principal."""
        while True:
            try:
                opcao = self.menu_principal()

                if opcao == "0":
                    print("\n👋 Até logo!")
                    break
                elif opcao == "1":
                    self.tela_login()
                elif opcao == "2":
                    self.tela_cadastro()
                elif opcao == "3":
                    self.tela_pedalada()
                elif opcao == "4":
                    self.tela_minhas_estatisticas()
                elif opcao == "5":
                    self.tela_ranking()
                elif opcao == "6":
                    self.tela_estatisticas_gerais()
                else:
                    print("\n❌ Opção inválida!")
                    time.sleep(1)

            except KeyboardInterrupt:
                print("\n\n👋 Saindo...")
                break
            except Exception as e:
                print(f"\n❌ Erro: {e}")
                self.pausar()