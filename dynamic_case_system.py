#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Динамическая система кейсов - автоматически подстраивается под цену гема"""

import asyncio
import aiosqlite
import os

# Путь к базе данных
if os.path.exists("/data") and os.path.isdir("/data"):
    DB_PATH = "/data/bot.db"
else:
    DB_PATH = os.path.join(os.path.dirname(__file__), "bot.db")

async def update_case_rewards_for_gem_price():
    """Обновляет награды в кейсах в соответствии с текущей ценой гема"""
    
    print("=" * 60)
    print("🎰 ДИНАМИЧЕСКОЕ ОБНОВЛЕНИЕ КЕЙСОВ")
    print("=" * 60)
    
    async with aiosqlite.connect(DB_PATH) as db:
        # 1. Получаем текущую цену гема
        async with db.execute("SELECT value FROM settings WHERE key='gem_price_cents'") as cur:
            row = await cur.fetchone()
            gem_price_cents = int(row[0]) if row and row[0] is not None else 100
        
        gem_price_rub = gem_price_cents / 100
        print(f"💰 Текущая цена 1💎: {gem_price_rub:.2f} ₽")
        
        # 2. Получаем все активные кейсы за гемы
        async with db.execute("SELECT id, price_gems FROM cases WHERE is_active=1 AND price_gems > 0") as cur:
            gem_cases = await cur.fetchall()
        
        print(f"📦 Найдено кейсов за гемы: {len(gem_cases)}")
        
        for case_id, price_gems in gem_cases:
            print(f"\n🔧 Обновление кейса ID {case_id} (стоимость: {price_gems}💎 = {price_gems * gem_price_rub:.2f}₽)")
            
            # Удаляем старые награды
            await db.execute("DELETE FROM case_rewards WHERE case_id=?", (case_id,))
            
            # Создаем новые награды на основе текущей цены гема
            rewards = create_dynamic_rewards_for_gems(price_gems, gem_price_cents)
            
            # Добавляем новые награды
            for reward in rewards:
                await db.execute(
                    "INSERT INTO case_rewards(case_id, kind, min_cents, max_cents, gems_value, weight) VALUES(?,?,?,?,?,?)",
                    (case_id, reward[0], reward[1], reward[2], reward[3], reward[4])
                )
            
            print(f"✅ Добавлено наград: {len(rewards)}")
            
            # Показываем примеры наград
            show_reward_examples(rewards, price_gems, gem_price_rub)
        
        await db.commit()
        print("\n🎉 КЕЙСЫ ОБНОВЛЕНЫ ПОД ТЕКУЩУЮ ЦЕНУ ГЕМА!")
        print("=" * 60)

def create_dynamic_rewards_for_gems(gems_cost, gem_price_cents):
    """Создает динамические награды для кейса за гемы на основе текущей цены"""
    
    # Стоимость кейса в центах
    case_cents = gems_cost * gem_price_cents
    
    # Базовые проценты от стоимости кейса
    rewards = [
        # 60% - мелкие выигрыши (20-70% от ставки)
        ('stars', int(case_cents * 0.2), int(case_cents * 0.3), None, 3.0),   # 20-30% от ставки
        ('stars', int(case_cents * 0.4), int(case_cents * 0.5), None, 2.0),   # 40-50% от ставки
        ('stars', int(case_cents * 0.6), int(case_cents * 0.7), None, 1.5),   # 60-70% от ставки
        
        # 25% - средние выигрыши (70-120% от ставки)
        ('stars', int(case_cents * 0.8), int(case_cents * 1.0), None, 1.0),   # 80-100% от ставки
        ('stars', int(case_cents * 1.1), int(case_cents * 1.2), None, 0.8),   # 110-120% от ставки
        
        # 10% - крупные выигрыши (120-200% от ставки)
        ('stars', int(case_cents * 1.3), int(case_cents * 1.5), None, 0.5),   # 130-150% от ставки
        ('stars', int(case_cents * 1.8), int(case_cents * 2.0), None, 0.3),   # 180-200% от ставки
        
        # 4% - очень крупные выигрыши (200-300% от ставки)
        ('stars', int(case_cents * 2.5), int(case_cents * 3.0), None, 0.1),   # 250-300% от ставки
        
        # 1% - джекпот (300%+ от ставки)
        ('stars', int(case_cents * 5.0), int(case_cents * 5.0), None, 0.05),  # 500% от ставки
        
        # Редкие гемы (пропорционально стоимости)
        ('gems', None, None, max(1, gems_cost // 2), 0.3),  # 1/2 от стоимости кейса
        
        # Пустота (редко)
        ('nothing', None, None, None, 0.5),
    ]
    
    return rewards

def show_reward_examples(rewards, gems_cost, gem_price_rub):
    """Показывает примеры наград для кейса"""
    
    case_rub = gems_cost * gem_price_rub
    
    print(f"   📊 Примеры наград для кейса за {gems_cost}💎 ({case_rub:.2f}₽):")
    
    # Показываем несколько примеров
    examples = []
    for reward in rewards:
        if reward[0] == 'stars' and reward[1] is not None and reward[2] is not None:
            min_stars = reward[1] / 100  # центы в звезды
            max_stars = reward[2] / 100
            min_pct = (min_stars / case_rub) * 100
            max_pct = (max_stars / case_rub) * 100
            examples.append(f"      {min_stars:.0f}-{max_stars:.0f}⭐ ({min_pct:.0f}-{max_pct:.0f}% от ставки)")
    
    # Показываем первые 3 примера
    for example in examples[:3]:
        print(example)

async def set_gem_price_and_update_cases(new_price_rub):
    """Устанавливает новую цену гема и обновляет все кейсы"""
    
    print("=" * 60)
    print(f"💰 УСТАНОВКА НОВОЙ ЦЕНЫ ГЕМА: {new_price_rub:.2f} ₽")
    print("=" * 60)
    
    async with aiosqlite.connect(DB_PATH) as db:
        # 1. Устанавливаем новую цену гема
        new_price_cents = int(new_price_rub * 100)
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('gem_price_cents', ?)",
            (str(new_price_cents),)
        )
        
        print(f"✅ Цена гема установлена: {new_price_rub:.2f} ₽")
        
        # 2. Обновляем награды в кейсах
        await update_case_rewards_for_gem_price()
        
        print(f"\n🎉 ВСЕ КЕЙСЫ ОБНОВЛЕНЫ ПОД НОВУЮ ЦЕНУ!")
        print(f"💰 Теперь 1💎 = {new_price_rub:.2f} ₽")
        print("📊 Все награды пересчитаны пропорционально")

async def show_current_system():
    """Показывает текущую систему кейсов"""
    
    print("\n📊 ТЕКУЩАЯ СИСТЕМА КЕЙСОВ:")
    print("-" * 50)
    
    async with aiosqlite.connect(DB_PATH) as db:
        # Показываем цену гема
        async with db.execute("SELECT value FROM settings WHERE key='gem_price_cents'") as cur:
            row = await cur.fetchone()
            gem_price_cents = int(row[0]) if row and row[0] is not None else 100
        
        gem_price_rub = gem_price_cents / 100
        print(f"💰 Цена 1💎: {gem_price_rub:.2f} ₽")
        
        # Показываем кейсы за гемы
        async with db.execute("""
            SELECT c.id, c.title, c.price_gems, 
                   COUNT(cr.id) as reward_count
            FROM cases c
            LEFT JOIN case_rewards cr ON c.id = cr.case_id
            WHERE c.is_active = 1 AND c.price_gems > 0
            GROUP BY c.id
        """) as cur:
            cases = await cur.fetchall()
        
        print(f"\n📦 КЕЙСЫ ЗА ГЕМЫ ({len(cases)}):")
        for case_id, title, price_gems, reward_count in cases:
            cost_rub = price_gems * gem_price_rub
            print(f"  ID {case_id}: {title} ({price_gems}💎 = {cost_rub:.2f}₽) - {reward_count} наград")
            
            # Показываем примеры наград для этого кейса
            async with db.execute("""
                SELECT kind, min_cents, max_cents, weight 
                FROM case_rewards 
                WHERE case_id = ? AND kind = 'stars' 
                ORDER BY min_cents ASC 
                LIMIT 3
            """, (case_id,)) as cur:
                rewards = await cur.fetchall()
            
            if rewards:
                print(f"    Примеры наград:")
                for kind, min_cents, max_cents, weight in rewards:
                    if min_cents and max_cents:
                        min_stars = min_cents / 100
                        max_stars = max_cents / 100
                        min_pct = (min_stars / cost_rub) * 100
                        max_pct = (max_stars / cost_rub) * 100
                        print(f"      {min_stars:.0f}-{max_stars:.0f}⭐ ({min_pct:.0f}-{max_pct:.0f}% от ставки)")

async def main():
    """Главное меню"""
    
    while True:
        print("\n" + "=" * 60)
        print("🎰 ДИНАМИЧЕСКАЯ СИСТЕМА КЕЙСОВ")
        print("=" * 60)
        print("1. Показать текущую систему")
        print("2. Обновить кейсы под текущую цену гема")
        print("3. Установить новую цену гема и обновить кейсы")
        print("4. Выход")
        
        choice = input("\nВыберите действие (1-4): ")
        
        if choice == "1":
            await show_current_system()
        elif choice == "2":
            await update_case_rewards_for_gem_price()
        elif choice == "3":
            try:
                new_price = float(input("Введите новую цену гема в рублях (например, 30.00): "))
                if new_price > 0:
                    await set_gem_price_and_update_cases(new_price)
                else:
                    print("❌ Цена должна быть больше 0")
            except ValueError:
                print("❌ Неверный формат цены")
        elif choice == "4":
            print("👋 До свидания!")
            break
        else:
            print("❌ Неверный выбор")

if __name__ == "__main__":
    print("🎰 Запуск динамической системы кейсов...")
    asyncio.run(main())





