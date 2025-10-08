#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from nonebot import on_notice, on_command, get_bots, require
from nonebot.adapters.onebot.v11 import Bot, Event, GroupRecallNoticeEvent, PrivateMessageEvent
from nonebot.typing import T_State
from nonebot.log import logger
from nonebot.params import CommandArg
from nonebot.adapters.onebot.v11.message import Message, MessageSegment
import datetime
import sqlite3
import os
import json

# 数据库文件路径
DB_FILE = "message_records.db"

# 初始化数据库
def init_database():
    """初始化SQLite数据库"""
    try:
        # 连接数据库，如果不存在则创建
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        # 创建撤回消息记录表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS recall_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER,
                user_id INTEGER,
                user_name TEXT,
                message_id INTEGER,
                message_content TEXT,
                recall_time TEXT,
                message_time TEXT
            )
        ''')
        
        # 创建头衔修改记录表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS title_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER,
                user_id INTEGER,
                user_name TEXT,
                old_title TEXT,
                new_title TEXT,
                change_time TEXT
            )
        ''')
        
        # 提交并关闭连接
        conn.commit()
        conn.close()
        
        logger.info("数据库初始化成功")
    except Exception as e:
        logger.error(f"数据库初始化失败: {e}")

# 记录撤回消息
def record_recall_message(group_id, user_id, user_name, message_id, message_content, message_time):
    """记录撤回的消息"""
    try:
        recall_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 连接数据库
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        # 插入记录
        cursor.execute(
            "INSERT INTO recall_records (group_id, user_id, user_name, message_id, message_content, recall_time, message_time) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (group_id, user_id, user_name, message_id, message_content, recall_time, message_time)
        )
        
        # 提交并关闭连接
        conn.commit()
        conn.close()
        
        logger.info(f"记录撤回消息成功: 群{group_id} 用户{user_id}({user_name})")
    except Exception as e:
        logger.error(f"记录撤回消息失败: {e}")

# 查询撤回消息记录
def query_recall_records(group_id=None, user_id=None, start_time=None, end_time=None, limit=50):
    """查询撤回消息记录"""
    try:
        # 连接数据库
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        # 构建查询语句
        query = "SELECT * FROM recall_records WHERE 1=1"
        params = []
        
        if group_id:
            query += " AND group_id = ?"
            params.append(group_id)
        
        if user_id:
            query += " AND user_id = ?"
            params.append(user_id)
        
        if start_time:
            query += " AND recall_time >= ?"
            params.append(start_time)
        
        if end_time:
            query += " AND recall_time <= ?"
            params.append(end_time)
        
        # 添加排序和限制
        query += " ORDER BY recall_time DESC LIMIT ?"
        params.append(limit)
        
        # 执行查询
        cursor.execute(query, params)
        records = cursor.fetchall()
        
        # 关闭连接
        conn.close()
        
        # 转换为字典列表
        result = []
        for record in records:
            result.append({
                "id": record[0],
                "group_id": record[1],
                "user_id": record[2],
                "user_name": record[3],
                "message_id": record[4],
                "message_content": record[5],
                "recall_time": record[6],
                "message_time": record[7]
            })
        
        return result
    except Exception as e:
        logger.error(f"查询撤回消息记录失败: {e}")
        return []

# 记录头衔修改
def record_title_change(group_id, user_id, user_name, old_title, new_title):
    """记录头衔修改记录"""
    try:
        change_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 连接数据库
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        # 插入记录
        cursor.execute(
            "INSERT INTO title_records (group_id, user_id, user_name, old_title, new_title, change_time) VALUES (?, ?, ?, ?, ?, ?)",
            (group_id, user_id, user_name, old_title, new_title, change_time)
        )
        
        # 提交并关闭连接
        conn.commit()
        conn.close()
        
        logger.info(f"记录头衔修改成功: 群{group_id} 用户{user_id}({user_name}) 从{old_title}修改为{new_title}")
    except Exception as e:
        logger.error(f"记录头衔修改失败: {e}")

# 查询头衔修改记录
def query_title_records(group_id=None, user_id=None, start_time=None, end_time=None, limit=50):
    """查询头衔修改记录"""
    try:
        # 连接数据库
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        # 构建查询语句
        query = "SELECT * FROM title_records WHERE 1=1"
        params = []
        
        if group_id:
            query += " AND group_id = ?"
            params.append(group_id)
        
        if user_id:
            query += " AND user_id = ?"
            params.append(user_id)
        
        if start_time:
            query += " AND change_time >= ?"
            params.append(start_time)
        
        if end_time:
            query += " AND change_time <= ?"
            params.append(end_time)
        
        # 添加排序和限制
        query += " ORDER BY change_time DESC LIMIT ?"
        params.append(limit)
        
        # 执行查询
        cursor.execute(query, params)
        records = cursor.fetchall()
        
        # 关闭连接
        conn.close()
        
        # 转换为字典列表
        result = []
        for record in records:
            result.append({
                "id": record[0],
                "group_id": record[1],
                "user_id": record[2],
                "user_name": record[3],
                "old_title": record[4],
                "new_title": record[5],
                "change_time": record[6]
            })
        
        return result
    except Exception as e:
        logger.error(f"查询头衔修改记录失败: {e}")
        return []

# 处理撤回消息事件
recall_handler = on_notice(priority=10, block=False)

@recall_handler.handle()
async def handle_recall(bot: Bot, event: GroupRecallNoticeEvent, state: T_State):
    """处理群消息撤回事件"""
    # 只处理群消息撤回
    if not isinstance(event, GroupRecallNoticeEvent):
        return
    
    # 获取撤回消息的信息
    group_id = event.group_id
    user_id = event.user_id
    message_id = event.message_id
    
    try:
        # 获取撤回消息的详细内容
        # 注意：由于OneBot协议的限制，机器人只能获取到2分钟内的消息
        # 这里使用模拟数据，实际应用中需要根据实际情况调整
        message_content = f"[消息已撤回] 用户{user_id}在群{group_id}撤回了一条消息"
        message_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 获取用户昵称
        user_info = await bot.get_group_member_info(group_id=group_id, user_id=user_id)
        user_name = user_info.get("nickname", str(user_id))
        
        # 记录撤回消息
        record_recall_message(group_id, user_id, user_name, message_id, message_content, message_time)
        
        logger.info(f"检测到撤回消息: 群{group_id} 用户{user_id}({user_name}) 撤回了消息{message_id}")
    except Exception as e:
        logger.error(f"处理撤回消息失败: {e}")

# 查看撤回记录的命令（仅管理员私信可用）
view_recall_cmd = on_command("查看撤回记录", aliases={"撤回记录"}, priority=5, block=True)

@view_recall_cmd.handle()
async def handle_view_recall(bot: Bot, event: PrivateMessageEvent, state: T_State, args: Message = CommandArg()):
    """处理查看撤回记录的请求"""
    # 检查是否为私聊
    if not isinstance(event, PrivateMessageEvent):
        await view_recall_cmd.finish("请私聊我查看撤回记录")
        return
    
    # 检查是否为管理员或群主
    admin_user_id = event.user_id
    
    # 先检查是否为超级用户
    if not await is_superuser(admin_user_id):
        # 不是超级用户，检查是否为某个群的群主
        is_group_owner = False
        
        try:
            # 获取机器人加入的所有群
            groups = await bot.get_group_list()
            
            # 遍历所有群，检查用户是否为某个群的群主
            for group in groups:
                group_id = group.get("group_id")
                if group_id:
                    try:
                        # 获取用户在该群的信息
                        member_info = await bot.get_group_member_info(group_id=group_id, user_id=admin_user_id)
                        # 检查是否为群主（权限为1表示群主）
                        if member_info.get("role") == "owner":
                            is_group_owner = True
                            break
                    except Exception:
                        # 如果获取失败（可能用户不在该群），继续检查下一个群
                        continue
        except Exception as e:
            logger.error(f"检查群主权限失败: {e}")
        
        # 如果既不是超级用户也不是群主，拒绝访问
        if not is_group_owner:
            await view_recall_cmd.finish("抱歉，只有管理员或群主才能查看撤回记录")
            return
    
    # 解析参数
    args_text = args.extract_plaintext().strip()
    group_id = None
    target_user_id = None  # 修改变量名，避免与admin_user_id冲突
    
    if args_text:
        # 简单解析参数，格式：群号 [用户号]
        parts = args_text.split()
        if parts:
            try:
                group_id = int(parts[0])
            except ValueError:
                pass
            
            if len(parts) > 1:
                try:
                    target_user_id = int(parts[1])  # 使用新变量名
                except ValueError:
                    pass
    
    # 查询撤回记录
    records = query_recall_records(group_id=group_id, user_id=target_user_id)
    
    if not records:
        await view_recall_cmd.finish("暂无撤回记录")
        return
    
    # 构建回复消息
    reply = "撤回消息记录：\n"
    for record in records:
        reply += f"\n[{record['recall_time']}]\n"
        reply += f"群：{record['group_id']}\n"
        reply += f"用户：{record['user_name']}({record['user_id']})\n"
        reply += f"消息：{record['message_content']}\n"
        reply += "------------------------"
    
    # 发送回复（注意消息长度限制）
    if len(reply) > 4000:
        # 消息过长，分段发送
        await bot.send(event=event, message="撤回记录较多，将分多次发送")
        
        # 分段发送
        segments = []
        current_segment = "撤回消息记录（1）：\n"
        count = 1
        
        for record in records:
            record_text = f"\n[{record['recall_time']}]\n"
            record_text += f"群：{record['group_id']}\n"
            record_text += f"用户：{record['user_name']}({record['user_id']})\n"
            record_text += f"消息：{record['message_content']}\n"
            record_text += "------------------------"
            
            if len(current_segment) + len(record_text) > 4000:
                segments.append(current_segment)
                count += 1
                current_segment = f"撤回消息记录（{count}）：\n"
            
            current_segment += record_text
        
        # 添加最后一个分段
        if current_segment:
            segments.append(current_segment)
        
        # 发送所有分段
        for segment in segments:
            await bot.send(event=event, message=segment)
            # 避免发送过快被限制
            import asyncio
            await asyncio.sleep(1)
    else:
        await view_recall_cmd.finish(reply)

# 查看头衔修改记录的命令
view_title_cmd = on_command("查看头衔记录", aliases={"头衔记录"}, priority=5, block=True)

@view_title_cmd.handle()
async def handle_view_title(bot: Bot, event: Event, state: T_State, args: Message = CommandArg()):
    """处理查看头衔记录的请求"""
    # 检查是否为管理员或查看自己的记录
    user_id = event.user_id
    args_text = args.extract_plaintext().strip()
    
    target_user_id = None
    if args_text:
        try:
            target_user_id = int(args_text)
        except ValueError:
            pass
    
    # 如果指定了目标用户，需要管理员或群主权限
    if target_user_id and target_user_id != user_id:
        # 先检查是否为超级用户
        if not await is_superuser(user_id):
            # 不是超级用户，检查是否为群主
            is_group_owner = False
            
            try:
                # 获取机器人加入的所有群
                groups = await bot.get_group_list()
                
                # 遍历所有群，检查用户是否为某个群的群主
                for group in groups:
                    group_id = group.get("group_id")
                    if group_id:
                        try:
                            # 获取用户在该群的信息
                            member_info = await bot.get_group_member_info(group_id=group_id, user_id=user_id)
                            # 检查是否为群主
                            if member_info.get("role") == "owner":
                                is_group_owner = True
                                break
                        except Exception:
                            # 如果获取失败（可能用户不在该群），继续检查下一个群
                            continue
            except Exception as e:
                logger.error(f"检查群主权限失败: {e}")
            
            # 如果既不是超级用户也不是群主，拒绝访问
            if not is_group_owner:
                await view_title_cmd.finish("抱歉，只有管理员或群主才能查看其他用户的头衔记录")
                return
    else:
        # 查看自己的记录
        target_user_id = user_id
    
    # 查询头衔记录
    group_id = None
    if hasattr(event, "group_id"):
        group_id = event.group_id
    
    records = query_title_records(group_id=group_id, user_id=target_user_id)
    
    if not records:
        await view_title_cmd.finish("暂无头衔修改记录")
        return
    
    # 构建回复消息
    reply = "头衔修改记录：\n"
    for record in records:
        reply += f"\n[{record['change_time']}]\n"
        reply += f"群：{record['group_id']}\n"
        reply += f"用户：{record['user_name']}({record['user_id']})\n"
        reply += f"从 '{record['old_title'] or '无'}' 修改为 '{record['new_title'] or '无'}'\n"
        reply += "------------------------"
    
    # 发送回复
    await view_title_cmd.finish(reply)

# 检查是否为超级用户
async def is_superuser(user_id):
    """检查用户是否为超级用户"""
    from nonebot import get_driver
    driver = get_driver()
    superusers = driver.config.superusers
    
    return str(user_id) in superusers

# 初始化插件
def plugin_init():
    """插件初始化"""
    # 初始化数据库
    init_database()
    
    logger.info("消息记录插件已初始化成功")

# 启动时初始化
plugin_init()