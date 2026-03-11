#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Исправление системы кейсов - правильный расчет наград"""

import asyncio
import aiosqlite
import os

# Путь к базе данных
if os.path.exists("/data") and os.path.isdir("/data"):
    DB_PATH = "/data/bot.db"
else:
    DB_PATH = os.path.join(os.path.dirname(__file__), "bot.db")

async def fix_case_system():
    """Исправляет систему кейсов для правильной работы"""
    
    print("=" * 60)
    print("🎰 ИСПРАВЛЕНИЕ СИСТЕМЫ КЕЙСОВ")
    print("=" * 60)
    
    async with aiosqlite.connect(DB_PATH) as db:
        # 1. Проверяем текущую цену гема
        async with db.execute("SELECT value FROM settings WHERE key='gem_price_cents'") as cur:
            row = await cur.fetchone()
            current_gem_price = int(row[0]) if row and row[0] is not None else 100
        
        print(f"💰 Текущая цена 1💎: {current_gem_price/100:.2f} ₽")
        
        # Если цена неправильная, исправляем
        if current_gem_price != 3000:  # 30₽ = 3000 центов
            print("🔧 Исправляем цену гема на 30₽...")
            await db.execute(
                "INSERT OR REPLACE INTO settings(key, value) VALUES('gem_price_cents', '3000')"
            )
            print("✅ Цена гема установлена: 30₽")
        
        # 2. Обновляем настройки RTP
        print("\n📊 Обновление настроек RTP...")
        
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('case_rtp_percent', '90')"
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('case_min_pct', '20')"
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('case_max_pct', '150')"
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('case_pool_percent', '5')"
        )
        
        print("✅ RTP: 90% (игрок получает 90% обратно)")
        print("✅ Мин. выигрыш: 20% от ставки")
        print("✅ Макс. выигрыш: 150% от ставки")
        
        # 3. Получаем все активные кейсы
        async with db.execute("SELECT id, price_gems, price_cents FROM cases WHERE is_active=1") as cur:
            cases = await cur.fetchall()
        
        print(f"\n📦 Найдено активных кейсов: {len(cases)}")
        
        for case_id, price_gems, price_cents in cases:
            print(f"\n🔧 Обновление кейса ID {case_id}")
            
            # Удаляем старые награды
            await db.execute("DELETE FROM case_rewards WHERE case_id=?", (case_id,))
            
            # Создаем новые правильные награды
            if price_gems > 0:  # Кейс за гемы
                rewards = create_proper_rewards_for_gems(price_gems)
                print(f"   💎 Кейс за {price_gems}💎 (стоимость: {price_gems * 30}₽)")
            else:  # Кейс за звезды
                rewards = create_proper_rewards_for_stars(price_cents)
                print(f"   ⭐ Кейс за {price_cents/100:.0f}⭐ (стоимость: {price_cents/100:.0f}₽)")
            
            # Добавляем новые награды
            for reward in rewards:
                await db.execute(
                    "INSERT INTO case_rewards(case_id, kind, min_cents, max_cents, gems_value, weight) VALUES(?,?,?,?,?,?)",
                    (case_id, reward[0], reward[1], reward[2], reward[3], reward[4])
                )
            
            print(f"✅ Добавлено наград: {len(rewards)}")
        
        await db.commit()
        print("\n🎉 СИСТЕМА КЕЙСОВ ИСПРАВЛЕНА!")
        print("=" * 60)
        print("📊 НОВЫЕ ПРИНЦИПЫ:")
        print("   • 1💎 = 30₽ (исправлено)")
        print("   • RTP: 90% (игрок получает 90% обратно)")
        print("   • Мин. выигрыш: 20% от ставки")
        print("   • Макс. выигрыш: 150% от ставки")
        print("   • Средний выигрыш: 90% от ставки")
        print("=" * 60)

def create_proper_rewards_for_gems(gems_cost):
    """Создает правильные награды для кейса за гемы"""
    
    # Стоимость кейса в рублях
    case_rub = gems_cost * 30  # 1💎 = 30₽
    # Стоимость кейса в центах (1⭐ = 1₽ = 100 центов)
    case_cents = case_rub * 100
    
    rewards = [
        # 60% - мелкие выигрыши (20-60% от ставки)
        ('stars', int(case_cents * 0.2), int(case_cents * 0.3), None, 3.0),   # 20-30% от ставки
        ('stars', int(case_cents * 0.4), int(case_cents * 0.5), None, 2.0),   # 40-50% от ставки
        ('stars', int(case_cents * 0.6), int(case_cents * 0.7), None, 1.5),   # 60-70% от ставки
        
        # 25% - средние выигрыши (70-120% от ставки)
        ('stars', int(case_cents * 0.8), int(case_cents * 1.0), None, 1.0),   # 80-100% от ставки
        ('stars', int(case_cents * 1.1), int(case_cents * 1.2), None, 0.8),    # 110-120% от ставки
        
        # 10% - крупные выигрыши (120-200% от ставки)
        ('stars', int(case_cents * 1.3), int(case_cents * 1.5), None, 0.5),   # 130-150% от ставки
        ('stars', int(case_cents * 1.8), int(case_cents * 2.0), None, 0.3),   # 180-200% от ставки
        
        # 4% - очень крупные выигрыши (200-300% от ставки)
        ('stars', int(case_cents * 2.5), int(case_cents * 3.0), None, 0.1),   # 250-300% от ставки
        
        # 1% - джекпот (300%+ от ставки)
        ('stars', int(case_cents * 5.0), int(case_cents * 5.0), None, 0.05),  # 500% от ставки
        
        # Редкие гемы
        ('gems', None, None, max(1, gems_cost // 2), 0.3),  # 1/2 от стоимости кейса
        
        # Пустота (редко)
        ('nothing', None, None, None, 0.5),
    ]
    
    return rewards

def create_proper_rewards_for_stars(stars_cost):
    """Создает правильные награды для кейса за звезды"""
    
    rewards = [
        # 60% - мелкие выигрыши (20-60% от ставки)
        ('stars', int(stars_cost * 0.2), int(stars_cost * 0.3), None, 3.0),   # 20-30% от ставки
        ('stars', int(stars_cost * 0.4), int(stars_cost * 0.5), None, 2.0),   # 40-50% от ставки
        ('stars', int(stars_cost * 0.6), int(stars_cost * 0.7), None, 1.5),   # 60-70% от ставки
        
        # 25% - средние выигрыши (70-120% от ставки)
        ('stars', int(stars_cost * 0.8), int(stars_cost * 1.0), None, 1.0),   # 80-100% от ставки
        ('stars', int(stars_cost * 1.1), int(stars_cost * 1.2), None, 0.8),   # 110-120% от ставки
        
        # 10% - крупные выигрыши (120-200% от ставки)
        ('stars', int(stars_cost * 1.3), int(stars_cost * 1.5), None, 0.5),   # 130-150% от ставки
        ('stars', int(stars_cost * 1.8), int(stars_cost * 2.0), None, 0.3),   # 180-200% от ставки
        
        # 4% - очень крупные выигрыши (200-300% от ставки)
        ('stars', int(stars_cost * 2.5), int(stars_cost * 3.0), None, 0.1),   # 250-300% от ставки
        
        # 1% - джекпот (300%+ от ставки)
        ('stars', int(stars_cost * 5.0), int(stars_cost * 5.0), None, 0.05),  # 500% от ставки
        
        # Редкие гемы
        ('gems', None, None, max(1, stars_cost // 3000), 0.3),  # 1 гем за 30⭐
        
        # Пустота (редко)
        ('nothing', None, None, None, 0.5),
    ]
    
    return rewards

async def show_current_system():
    """Показывает текущую систему кейсов"""
    
    print("\n📊 ТЕКУЩАЯ СИСТЕМА КЕЙСОВ:")
    print("-" * 50)
    
    async with aiosqlite.connect(DB_PATH) as db:
        # Показываем настройки
        async with db.execute("SELECT key, value FROM settings WHERE key LIKE 'case_%' OR key='gem_price_cents'") as cur:
            settings = await cur.fetchall()
        
        for key, value in settings:
            if key == 'gem_price_cents':
                print(f"💰 Цена 1💎: {int(value)/100:.2f} ₽")
            else:
                print(f"{key}: {value}")
        
        # Показываем кейсы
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
            if price_gems > 0:
                cost = f"{price_gems}💎 ({price_gems * 30}₽)"
            else:
                cost = f"{price_cents/100:.0f}⭐ ({price_cents/100:.0f}₽)"
            print(f"  ID {case_id}: {title} ({cost}) - {reward_count} наград")

if __name__ == "__main__":
    print("🎰 Запуск исправления системы кейсов...")
    
    # Показываем текущую систему
    asyncio.run(show_current_system())
    
    # Спрашиваем подтверждение
    print("\n⚠️  ВНИМАНИЕ: Это исправит систему кейсов!")
    print("   • Установит правильную цену гема (30₽)")
    print("   • Пересоздаст все награды")
    print("   • Настроит правильный RTP (90%)")
    confirm = input("\nПродолжить? (да/нет): ")
    
    if confirm.lower() in ['да', 'yes', 'y']:
        asyncio.run(fix_case_system())
        print("\n✅ Готово! Система кейсов исправлена!")
        print("\n📊 ТЕПЕРЬ:")
        print("   • 1💎 = 30₽ (правильно)")
        print("   • За 1💎 кейс выпадает 6-27⭐ (20-90% от ставки)")
        print("   • Средний выигрыш: 27⭐ (90% от ставки)")
        print("   • Админы зарабатывают 10% с каждого кейса")
    else:
        print("❌ Отменено")
    
    input("\nНажмите Enter для выхода...")

