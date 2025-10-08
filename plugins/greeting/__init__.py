#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from nonebot import on_command, on_message, require
from nonebot.adapters.onebot.v11 import Bot, Event, Message, GroupMessageEvent
from nonebot.typing import T_State
import asyncio
import datetime
import random
import requests
import json
import aiohttp

# 启用定时任务
require("nonebot_plugin_apscheduler")
from nonebot_plugin_apscheduler import scheduler

# 定义节假日信息获取函数
async def get_holiday_info(date_str):
    """获取指定日期是否为节假日"""
    try:
        # 首先检查是否为周末
        date = datetime.datetime.strptime(date_str, "%Y-%m-%d")
        if date.weekday() in [5, 6]:
            return {"is_holiday": True, "name": "周末"}
        
        # 尝试调用在线节假日API
        try:
            # 使用免费的节假日API服务（实际使用时可能需要更换为更可靠的服务）
            # 这里使用了一个公开的API示例，实际使用时请确认API的可用性
            url = f"https://timor.tech/api/holiday/info/{date_str}"
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=5) as response:
                    if response.status == 200:
                        result = await response.json()
                        if result.get("type", {}).get("type") != 0:
                            # type不为0表示节假日
                            holiday_name = result.get("name", "节假日")
                            return {"is_holiday": True, "name": holiday_name}
        except Exception as api_error:
            print(f"节假日API调用失败: {api_error}")
            # API调用失败时，使用本地缓存的节假日数据作为备份
        
        # 本地缓存的2024年法定节假日数据（作为API调用失败的备份）
        holidays = {
            "2024-01-01": "元旦",
            "2024-02-10": "春节",
            "2024-02-11": "春节",
            "2024-02-12": "春节",
            "2024-02-13": "春节",
            "2024-02-14": "春节",
            "2024-04-04": "清明节",
            "2024-05-01": "劳动节",
            "2024-06-10": "端午节",
            "2024-09-17": "中秋节",
            "2024-10-01": "国庆节",
            "2024-10-02": "国庆节",
            "2024-10-03": "国庆节",
            "2024-10-04": "国庆节",
            "2024-10-05": "国庆节"
        }
        
        if date_str in holidays:
            return {"is_holiday": True, "name": holidays[date_str]}
        
        return {"is_holiday": False, "name": "工作日"}
    except Exception as e:
        print(f"获取节假日信息失败: {e}")
        return {"is_holiday": False, "name": "工作日"}

# 定义生成问候语的函数
def generate_greeting(holiday_name=None):
    """根据节假日生成不同的问候语"""
    if holiday_name:
        holiday_greetings = {
            "周末": ["周末快乐！", "周末好！", "周末愉快！"],
            "元旦": ["元旦快乐！", "新年快乐！", "新的一年，万事如意！"],
            "春节": ["春节快乐！", "新年大吉！", "恭喜发财！"],
            "清明节": ["清明节安康！", "缅怀先人，珍惜当下！"],
            "劳动节": ["劳动节快乐！", "劳动最光荣！"],
            "端午节": ["端午节安康！", "粽子节快乐！"],
            "中秋节": ["中秋节快乐！", "月圆人团圆！"],
            "国庆节": ["国庆节快乐！", "祖国万岁！", "节日快乐！"]
        }
        if holiday_name in holiday_greetings:
            return random.choice(holiday_greetings[holiday_name])
        return f"{holiday_name}快乐！"
    
    # 普通工作日的问候语
    normal_greetings = [
        "大家晚上好！",
        "晚上好呀！",
        "今天过得怎么样？",
        "晚上好，各位！",
        "忙碌了一天，好好休息哦！"
    ]
    return random.choice(normal_greetings)

# 判断是否为假期前一天函数已移除，根据用户需求不再特殊处理假期前一天

# 定时任务：每日晚上问好
@scheduler.scheduled_job(
    "cron",
    hour=20,
    minute=0,
    id="daily_greeting"
)
async def daily_greeting():
    """每日晚上8点发送问好消息"""
    try:
        # 获取明天的日期
        tomorrow = (datetime.datetime.now() + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
        
        # 获取明天是否为节假日（使用API判断）
        holiday_info = await get_holiday_info(tomorrow)
        
        # 根据是否为节假日生成问候语
        if holiday_info["is_holiday"]:
            # 节假日的问候语
            message = f"明天是{holiday_info['name']}，{generate_greeting(holiday_info['name'])}"
        else:
            # 普通工作日的问候语
            message = "大家晚上好！明天是工作日，早点休息哦！"
        
        # 获取所有群聊
        bot = None
        for b in get_bots().values():
            bot = b
            break
        
        if bot:
            # 获取所有群列表
            groups = await bot.get_group_list()
            for group in groups:
                group_id = group["group_id"]
                # 发送消息到每个群
                await bot.send_group_msg(group_id=group_id, message=message)
                # 避免发送过快被限制
                await asyncio.sleep(1)
    except Exception as e:
        print(f"发送每日问好失败: {e}")

# 手动触发问好命令
hello_cmd = on_command("hello", aliases={"你好", "早上好", "晚上好"}, priority=10, block=True)

@hello_cmd.handle()
async def handle_hello(bot: Bot, event: Event, state: T_State):
    """处理用户的问好命令"""
    # 获取明天的日期
    tomorrow = (datetime.datetime.now() + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    holiday_info = await get_holiday_info(tomorrow)
    
    if holiday_info["is_holiday"]:
        message = f"你好！明天是{holiday_info['name']}，{generate_greeting(holiday_info['name'])}"
    else:
        message = "你好！明天是工作日，提前准备哦！"
    
    await hello_cmd.finish(message)

# 获取所有机器人实例
def get_bots():
    """获取所有机器人实例"""
    from nonebot import get_bots as _get_bots
    return _get_bots()