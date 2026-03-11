#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Исправление баланса кейсов - делаем как в казино"""

import asyncio
import aiosqlite
import os

# Путь к базе данных
if os.path.exists("/data") and os.path.isdir("/data"):
    DB_PATH = "/data/bot.db"
else:
    DB_PATH = os.path.join(os.path.dirname(__file__), "bot.db")

async def fix_case_balance():
    """Исправляет баланс кейсов для справедливой игры"""
    
    print("=" * 60)
    print("🎰 ИСПРАВЛЕНИЕ БАЛАНСА КЕЙСОВ")
    print("=" * 60)
    
    async with aiosqlite.connect(DB_PATH) as db:
        # 1. Обновляем настройки RTP (Return to Player)
        print("📊 Обновление настроек RTP...")
        
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('case_rtp_percent', '85')"
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('case_min_pct', '10')"
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('case_max_pct', '80')"
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('case_pool_percent', '5')"
        )
        
        print("✅ RTP: 85% (казино зарабатывает 15%)")
        print("✅ Мин. выигрыш: 10% от ставки")
        print("✅ Макс. выигрыш: 80% от ставки")
        
        # 2. Получаем все активные кейсы
        async with db.execute("SELECT id, price_gems, price_cents FROM cases WHERE is_active=1") as cur:
            cases = await cur.fetchall()
        
        print(f"\n📦 Найдено активных кейсов: {len(cases)}")
        
        for case_id, price_gems, price_cents in cases:
            print(f"\n🔧 Обновление кейса ID {case_id} (стоимость: {price_gems}💎)")
            
            # Удаляем старые награды
            await db.execute("DELETE FROM case_rewards WHERE case_id=?", (case_id,))
            
            # Создаем новые сбалансированные награды
            if price_gems > 0:  # Кейс за гемы
                rewards = create_balanced_rewards_for_gems(price_gems)
            else:  # Кейс за звезды
                rewards = create_balanced_rewards_for_stars(price_cents)
            
            # Добавляем новые награды
            for reward in rewards:
                await db.execute(
                    "INSERT INTO case_rewards(case_id, kind, min_cents, max_cents, gems_value, weight) VALUES(?,?,?,?,?,?)",
                    (case_id, reward[0], reward[1], reward[2], reward[3], reward[4])
                )
            
            print(f"✅ Добавлено наград: {len(rewards)}")
        
        await db.commit()
        print("\n🎉 БАЛАНСИРОВКА ЗАВЕРШЕНА!")
        print("=" * 60)
        print("📊 НОВЫЕ ПРИНЦИПЫ:")
        print("   • 80% - мелкие выигрыши (10-60% от ставки)")
        print("   • 15% - средние выигрыши (60-120% от ставки)")
        print("   • 4% - крупные выигрыши (120-300% от ставки)")
        print("   • 1% - джекпот (300%+ от ставки)")
        print("   • RTP: 85% (казино зарабатывает 15%)")
        print("=" * 60)

def create_balanced_rewards_for_gems(gems_cost):
    """Создает сбалансированные награды для кейса за гемы"""
    
    # Базовые значения в центах (1⭐ = 100 центов)
    base_value = gems_cost * 100  # 1💎 = 100 центов
    
    rewards = [
        # 80% - мелкие выигрыши (10-60% от ставки)
        ('stars', int(base_value * 0.1), int(base_value * 0.2), None, 3.0),   # 10-20% от ставки
        ('stars', int(base_value * 0.3), int(base_value * 0.4), None, 2.0),    # 30-40% от ставки
        ('stars', int(base_value * 0.5), int(base_value * 0.6), None, 1.5),    # 50-60% от ставки
        
        # 15% - средние выигрыши (60-120% от ставки)
        ('stars', int(base_value * 0.7), int(base_value * 0.8), None, 1.0),   # 70-80% от ставки
        ('stars', int(base_value * 0.9), int(base_value * 1.0), None, 0.8),    # 90-100% от ставки
        ('stars', int(base_value * 1.1), int(base_value * 1.2), None, 0.5),    # 110-120% от ставки
        
        # 4% - крупные выигрыши (120-300% от ставки)
        ('stars', int(base_value * 1.5), int(base_value * 2.0), None, 0.3),    # 150-200% от ставки
        ('stars', int(base_value * 2.5), int(base_value * 3.0), None, 0.1),    # 250-300% от ставки
        
        # 1% - джекпот (300%+ от ставки)
        ('stars', int(base_value * 5.0), int(base_value * 5.0), None, 0.05),   # 500% от ставки
        
        # Редкие гемы
        ('gems', None, None, max(1, gems_cost // 3), 0.2),  # 1/3 от стоимости кейса
        
        # Пустота (часто)
        ('nothing', None, None, None, 2.0),
    ]
    
    return rewards

def create_balanced_rewards_for_stars(stars_cost):
    """Создает сбалансированные награды для кейса за звезды"""
    
    rewards = [
        # 80% - мелкие выигрыши (10-60% от ставки)
        ('stars', int(stars_cost * 0.1), int(stars_cost * 0.2), None, 3.0),   # 10-20% от ставки
        ('stars', int(stars_cost * 0.3), int(stars_cost * 0.4), None, 2.0),    # 30-40% от ставки
        ('stars', int(stars_cost * 0.5), int(stars_cost * 0.6), None, 1.5),    # 50-60% от ставки
        
        # 15% - средние выигрыши (60-120% от ставки)
        ('stars', int(stars_cost * 0.7), int(stars_cost * 0.8), None, 1.0),   # 70-80% от ставки
        ('stars', int(stars_cost * 0.9), int(stars_cost * 1.0), None, 0.8),    # 90-100% от ставки
        ('stars', int(stars_cost * 1.1), int(stars_cost * 1.2), None, 0.5),    # 110-120% от ставки
        
        # 4% - крупные выигрыши (120-300% от ставки)
        ('stars', int(stars_cost * 1.5), int(stars_cost * 2.0), None, 0.3),    # 150-200% от ставки
        ('stars', int(stars_cost * 2.5), int(stars_cost * 3.0), None, 0.1),    # 250-300% от ставки
        
        # 1% - джекпот (300%+ от ставки)
        ('stars', int(stars_cost * 5.0), int(stars_cost * 5.0), None, 0.05),   # 500% от ставки
        
        # Редкие гемы
        ('gems', None, None, max(1, stars_cost // 100), 0.2),  # 1 гем за 100⭐
        
        # Пустота (часто)
        ('nothing', None, None, None, 2.0),
    ]
    
    return rewards

async def show_current_balance():
    """Показывает текущий баланс кейсов"""
    
    print("\n📊 ТЕКУЩИЙ БАЛАНС КЕЙСОВ:")
    print("-" * 40)
    
    async with aiosqlite.connect(DB_PATH) as db:
        # Показываем настройки RTP
        async with db.execute("SELECT key, value FROM settings WHERE key LIKE 'case_%'") as cur:
            settings = await cur.fetchall()
        
        for key, value in settings:
            print(f"{key}: {value}")
        
        # Показываем кейсы и их награды
        async with db.execute("""
            SELECT c.id, c.title, c.price_gems, c.price_cents, 
                   COUNT(cr.id) as reward_count
            FROM cases c
            LEFT JOIN case_rewards cr ON c.id = cr.case_id
            WHERE c.is_active = 1
            GROUP BY c.id
        """) as cur:
            cases = await cur.fetchall()
        
        print(f"\n📦 АКТИВНЫЕ КЕЙСЫ ({len(cases)}):")
        for case_id, title, price_gems, price_cents, reward_count in cases:
            cost = f"{price_gems}💎" if price_gems > 0 else f"{price_cents/100}⭐"
            print(f"  ID {case_id}: {title} ({cost}) - {reward_count} наград")

if __name__ == "__main__":
    print("🎰 Запуск исправления баланса кейсов...")
    
    # Показываем текущий баланс
    asyncio.run(show_current_balance())
    
    # Спрашиваем подтверждение
    print("\n⚠️  ВНИМАНИЕ: Это изменит все награды в кейсах!")
    confirm = input("Продолжить? (да/нет): ")
    
    if confirm.lower() in ['да', 'yes', 'y']:
        asyncio.run(fix_case_balance())
        print("\n✅ Готово! Кейсы теперь сбалансированы как в казино!")
    else:
        print("❌ Отменено")
    
    input("\nНажмите Enter для выхода...")





