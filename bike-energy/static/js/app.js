// Controle de menus
function toggleMenu() {
    const nav = document.getElementById('mainNav');
    nav.classList.toggle('active');
}

function toggleUserMenu() {
    const userMenu = document.querySelector('.user-menu');
    userMenu.classList.toggle('active');
    
    // Fecha ao clicar fora
    if (userMenu.classList.contains('active')) {
        setTimeout(() => {
            document.addEventListener('click', function closeMenu(e) {
                if (!userMenu.contains(e.target)) {
                    userMenu.classList.remove('active');
                    document.removeEventListener('click', closeMenu);
                }
            });
        }, 100);
    }
}

function toggleMobileMenu() {
    const menu = document.getElementById('mobileMenu');
    menu.classList.toggle('active');
}

// Toggle de senha
function toggleSenha(id) {
    const input = document.getElementById(id);
    if (input) {
        input.type = input.type === 'password' ? 'text' : 'password';
    }
}

// Animações de entrada
document.addEventListener('DOMContentLoaded', function() {
    // Anima cards
    const cards = document.querySelectorAll('.stat-card, .ranking-item, .detail-card, .big-number');
    cards.forEach((card, index) => {
        card.style.opacity = '0';
        card.style.transform = 'translateY(20px)';
        setTimeout(() => {
            card.style.transition = 'all 0.5s ease';
            card.style.opacity = '1';
            card.style.transform = 'translateY(0)';
        }, index * 100);
    });
    
    // Atualização automática do ranking
    if (document.querySelector('.ranking-container')) {
        setInterval(async () => {
            try {
                const response = await fetch('/api/ranking');
                const data = await response.json();
                console.log('Ranking atualizado:', data);
            } catch (e) {
                console.error('Erro ao atualizar:', e);
            }
        }, 30000);
    }
    
    // Seleção de duração na pedalada
    const duracaoBtns = document.querySelectorAll('.duracao-btn');
    duracaoBtns.forEach(btn => {
        btn.addEventListener('click', function() {
            duracaoBtns.forEach(b => b.classList.remove('selected'));
            this.classList.add('selected');
        });
    });
});

// Confirmações
function confirmarSaida() {
    return confirm('Tem certeza que deseja sair?');
}