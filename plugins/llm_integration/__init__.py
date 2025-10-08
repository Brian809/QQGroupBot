#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from nonebot import on_message, require, get_driver, on_command
from nonebot.adapters.onebot.v11 import Bot, GroupMessageEvent, Message, MessageSegment, Event
from nonebot.typing import T_State
from nonebot.log import logger
from nonebot.params import CommandArg
import asyncio
import datetime
import os
import json
import requests
import traceback
import time
import re  # 添加re模块导入

# 加载配置
driver = get_driver()
config = driver.config

# 设置Kimi API密钥和配置
KIMI_API_KEY = getattr(config, "kimi_api_key", None)
KIMI_API_BASE_URL = getattr(config, "kimi_api_base_url", "https://api.moonshot.cn/v1")
KIMI_MODEL_NAME = getattr(config, "kimi_model_name", "moonshot-v1-8k")
LLM_TIMEOUT = getattr(config, "llm_timeout", 30)
DAILY_CALL_LIMIT = getattr(config, "daily_call_limit", 100)

# 添加全局请求限流参数 - 进一步提升限流
MIN_REQUEST_INTERVAL = 8  # 增加到8秒最小请求间隔
_last_api_call_time = 0

# 添加每分钟最大token数限制（根据Kimi API的TPM限制设置）
MAX_TOKENS_PER_MINUTE = 1000  # 假设API每分钟限制1000token
_current_tokens_this_minute = 0
_last_token_reset_time = time.time()

# 初始化Kimi客户端
client = None
if KIMI_API_KEY:
    # Kimi API使用requests库直接调用
    logger.info("Kimi大语言模型已成功配置")
else:
    # 如果没有配置API密钥，提供一个提示
    logger.warning("Kimi API密钥未配置，请在.env文件中设置KIMI_API_KEY")

# 创建调用计数记录文件
CALL_COUNT_FILE = "llm_call_count.json"

# 添加上下文存储文件
CONTEXT_FILE = "llm_context.json"
# 定义上下文最大消息数
MAX_CONTEXT_MESSAGES = 10

# 全局上下文字典，用于缓存
_context_cache = {}

# 初始化调用计数
def init_call_count():
    """初始化调用计数"""
    if not os.path.exists(CALL_COUNT_FILE):
        with open(CALL_COUNT_FILE, "w") as f:
            json.dump({}, f, ensure_ascii=False, indent=2)

# 获取今日调用计数
def get_today_call_count(user_id=None):
    """获取今日的调用计数"""
    init_call_count()
    today = datetime.date.today().isoformat()
    
    try:
        with open(CALL_COUNT_FILE, "r") as f:
            data = json.load(f)
        
        if today not in data:
            data[today] = {}
        
        if user_id:
            return data[today].get(user_id, 0)
        else:
            return sum(data[today].values())
    except Exception as e:
        logger.error(f"获取调用计数失败: {e}")
        return 0

# 增加调用计数
def increment_call_count(user_id):
    """增加用户的调用计数"""
    init_call_count()
    today = datetime.date.today().isoformat()
    
    try:
        with open(CALL_COUNT_FILE, "r") as f:
            data = json.load(f)
        
        if today not in data:
            data[today] = {}
        
        if user_id not in data[today]:
            data[today][user_id] = 0
        
        data[today][user_id] += 1
        
        with open(CALL_COUNT_FILE, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"更新调用计数失败: {e}")

# 检查并重置token计数
def check_and_reset_token_count():
    """检查并重置每分钟的token计数"""
    global _current_tokens_this_minute, _last_token_reset_time
    current_time = time.time()
    
    # 如果已经过了一分钟，重置计数
    if current_time - _last_token_reset_time > 60:
        _current_tokens_this_minute = 0
        _last_token_reset_time = current_time
    
    return _current_tokens_this_minute

# 增加token计数
def increment_token_count(tokens):
    """增加token计数"""
    global _current_tokens_this_minute
    _current_tokens_this_minute += tokens

# 初始化上下文存储
def init_context():
    """初始化上下文存储"""
    if not os.path.exists(CONTEXT_FILE):
        with open(CONTEXT_FILE, "w") as f:
            json.dump({}, f, ensure_ascii=False, indent=2)
    
    # 加载上下文到缓存
    try:
        with open(CONTEXT_FILE, "r") as f:
            global _context_cache
            _context_cache = json.load(f)
    except Exception as e:
        logger.error(f"加载上下文失败: {e}")
        _context_cache = {}

# 获取群聊上下文
def get_group_context(group_id):
    """获取指定群聊的上下文"""
    global _context_cache
    group_id_str = str(group_id)
    if group_id_str not in _context_cache:
        _context_cache[group_id_str] = []
    return _context_cache[group_id_str]

# 保存消息到上下文
def save_to_context(group_id, user_id, user_name, message, is_bot=False):
    """保存消息到上下文"""
    global _context_cache
    group_id_str = str(group_id)
    user_id_str = str(user_id)
    
    # 确保群聊存在于缓存中
    if group_id_str not in _context_cache:
        _context_cache[group_id_str] = []
    
    # 添加新消息
    message_entry = {
        "timestamp": datetime.datetime.now().isoformat(),
        "user_id": user_id_str,
        "user_name": user_name,
        "message": message,
        "is_bot": is_bot
    }
    
    _context_cache[group_id_str].append(message_entry)
    
    # 限制上下文长度
    if len(_context_cache[group_id_str]) > MAX_CONTEXT_MESSAGES:
        _context_cache[group_id_str] = _context_cache[group_id_str][-MAX_CONTEXT_MESSAGES:]
    
    # 保存到文件
    try:
        with open(CONTEXT_FILE, "w") as f:
            json.dump(_context_cache, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"保存上下文失败: {e}")

# 定义处理@消息的处理器 - 修改为只处理明确@机器人的消息
llm_handler = on_message(rule=lambda event: event.is_tome() if isinstance(event, GroupMessageEvent) else False, priority=5, block=False)

@llm_handler.handle()
async def handle_llm_request(bot: Bot, event: GroupMessageEvent, state: T_State):
    """处理群友@机器人的消息，并调用LLM模型"""
    # 检查是否被@ - 增加额外的安全检查
    if not event.is_tome():
        logger.debug(f"消息未@机器人，跳过LLM处理: {event.get_plaintext()}")
        return
    
    # 获取消息内容，去除@部分
    message_text = event.get_plaintext().strip()
    if not message_text:
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        await llm_handler.finish(at_msg + " 你@我有什么事吗？可以和我聊天或者让我帮你做些什么哦~")
    
    # 获取用户ID和群ID
    user_id = str(event.user_id)
    group_id = event.group_id
    
    # 获取用户昵称
    try:
        user_info = await bot.get_group_member_info(group_id=group_id, user_id=event.user_id)
        user_name = user_info.get("nickname", user_id)
    except Exception as e:
        logger.error(f"获取用户信息失败: {e}")
        user_name = user_id
    
    # 检查是否超过每日调用限制
    today_count = get_today_call_count(user_id)
    if today_count >= DAILY_CALL_LIMIT:
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        await llm_handler.finish(at_msg + f" 今日调用次数已达上限({DAILY_CALL_LIMIT}次)，请明天再试~")
    
    # 检查Kimi客户端是否初始化
    if not KIMI_API_KEY:
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        await llm_handler.finish(at_msg + " 抱歉，Kimi大语言模型尚未配置，请联系管理员设置API密钥。")
    
    # 检查token使用量是否超过限制
    current_tokens = check_and_reset_token_count()
    # 预估本次调用可能使用的token数（用户消息+系统提示词+响应）
    estimated_tokens = len(message_text) // 4 + 200  # 粗略估算，1个中文字≈2-3token，这里用4做除数留有余地
    if current_tokens + estimated_tokens > MAX_TOKENS_PER_MINUTE:
        wait_time = 60 - (time.time() - _last_token_reset_time)
        if wait_time > 0:
            logger.warning(f"当前每分钟token使用量已达上限，等待{wait_time:.2f}秒")
            # 添加@回复功能
            at_msg = MessageSegment.at(event.user_id)
            await llm_handler.finish(at_msg + f" 当前机器人响应过于繁忙，请等待{int(wait_time)}秒后再试")
    
    # 增加调用计数
    increment_call_count(user_id)
    
    # 发送"正在思考"的提示 - 使用bot.send而不是finish
    # 添加@回复功能
    at_msg = MessageSegment.at(event.user_id)
    await bot.send(event=event, message=at_msg + " 正在思考中，请稍候...")
    
    try:
        # 异步调用LLM模型，设置超时
        response = await asyncio.wait_for(
            call_llm_model(message_text, user_id, group_id, user_name),
            timeout=LLM_TIMEOUT
        )
        
        # 处理模型返回的结果
        await process_llm_response(bot, event, response, state)
    except asyncio.TimeoutError:
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        await bot.send(event=event, message=at_msg + " 思考时间过长，本次请求超时了，请稍后再试~")
        await llm_handler.finish()  # 结束处理流程
    except Exception as e:
        logger.error(f"调用Kimi大语言模型失败: {e}\n{traceback.format_exc()}")
        error_msg = str(e)
        # 改进错误处理，避免将内部异常暴露给用户
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        if "429" in error_msg:
            await bot.send(event=event, message=at_msg + " 当前API请求过于频繁，请稍后再试~\n提示：如果问题持续，可能是API密钥被多个服务共享，或每分钟token使用量超过限制")
        elif "FinishedException" in error_msg:
            # 对于内部的FinishedException异常，静默处理，避免重复报错
            logger.debug(f"捕获到FinishedException: {e}")
        else:
            # 对于其他错误，提供通用的友好提示
            await bot.send(event=event, message=at_msg + " 抱歉，处理请求时发生错误，请稍后再试~")

async def process_llm_response(bot: Bot, event: GroupMessageEvent, response, state: T_State):
    """处理LLM模型的响应"""
    # 添加@回复功能
    at_msg = MessageSegment.at(event.user_id)
    
    # 检查是否是特殊指令格式
    if response.startswith("[修改头衔]"):
        # 提取新头衔内容
        new_title = response[6:].strip()
        await handle_change_title(bot, event, new_title)
    elif response.startswith("[查看撤回记录]"):
        await bot.send(event=event, message=at_msg + " 请私聊我查看撤回记录")
        await llm_handler.finish()  # 结束处理流程
    elif response.startswith("[查看头衔记录]"):
        # 提取用户QQ号（可选）
        parts = response[7:].strip().split()
        target_user = parts[0] if parts else str(event.user_id)
        await handle_view_title_records(bot, event, target_user)
    else:
        # 处理回复中的@指令
        reply_message = await parse_mentions_in_response(bot, event.group_id, response)
        
        # 普通对话回复 - 使用bot.send而不是finish，然后显式调用finish
        # 添加@回复功能
        await bot.send(event=event, message=at_msg + " " + reply_message)
        
        # 获取用户昵称
        try:
            user_info = await bot.get_group_member_info(group_id=event.group_id, user_id=event.user_id)
            user_name = user_info.get("nickname", str(event.user_id))
        except Exception as e:
            logger.error(f"获取用户信息失败: {e}")
            user_name = str(event.user_id)
        
        # 保存机器人回复到上下文
        save_to_context(event.group_id, event.self_id, "机器人", response, is_bot=True)
        
        await llm_handler.finish()  # 结束处理流程

async def parse_mentions_in_response(bot: Bot, group_id, response):
    """解析回复中的@指令，将@用户QQ号转换为实际的@提及"""
    # 匹配@QQ号格式，如@123456789
    mention_pattern = r'@(\d+)'
    
    # 获取群成员列表
    try:
        group_members = await bot.get_group_member_list(group_id=group_id)
        member_ids = [str(member['user_id']) for member in group_members]
    except Exception as e:
        logger.error(f"获取群成员列表失败: {e}")
        member_ids = []
    
    # 创建回复消息
    reply_message = Message()
    last_end = 0
    
    # 查找所有@指令
    for match in re.finditer(mention_pattern, response):
        qq_number = match.group(1)
        start, end = match.span()
        
        # 添加@指令前的文本
        if start > last_end:
            reply_message += response[last_end:start]
        
        # 检查是否是有效的群成员
        if qq_number in member_ids:
            # 添加@提及
            reply_message += MessageSegment.at(int(qq_number))
        else:
            # 无效的QQ号，保留原始文本
            reply_message += response[start:end]
        
        last_end = end
    
    # 添加最后剩余的文本
    if last_end < len(response):
        reply_message += response[last_end:]
    
    return reply_message

async def handle_change_title(bot: Bot, event: GroupMessageEvent, new_title):
    """处理修改头衔的请求"""
    try:
        # 检查头衔长度是否合法（QQ头衔通常限制在12个字符以内）
        if len(new_title) > 12:
            # 添加@回复功能
            at_msg = MessageSegment.at(event.user_id)
            await bot.send(event=event, message=at_msg + " 头衔长度不能超过12个字符，请重新输入")
            await llm_handler.finish()
            return
        
        # 尝试修改头衔
        await bot.set_group_special_title(
            group_id=event.group_id,
            user_id=event.user_id,
            special_title=new_title,
            duration=-1  # 永久有效
        )
        
        # 记录修改记录（使用异步函数）
        await record_title_change_with_name(bot, event.group_id, event.user_id, new_title)
        
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        await bot.send(event=event, message=at_msg + f" 头衔修改成功！新头衔：{new_title}")
        
        # 保存机器人回复到上下文
        try:
            user_info = await bot.get_group_member_info(group_id=event.group_id, user_id=event.user_id)
            user_name = user_info.get("nickname", str(event.user_id))
        except Exception as e:
            logger.error(f"获取用户信息失败: {e}")
            user_name = str(event.user_id)
        save_to_context(event.group_id, event.self_id, "机器人", f"头衔修改成功！新头衔：{new_title}", is_bot=True)
        
        await llm_handler.finish()
    except Exception as e:
        logger.error(f"修改头衔失败: {e}")
        error_msg = str(e)
        # 改进错误处理，避免将内部异常暴露给用户
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        if "权限不足" in error_msg:
            await bot.send(event=event, message=at_msg + " 抱歉，机器人需要管理员权限才能修改群友的头衔")
        elif "ActionFailed" in error_msg:
            # 处理QQ API返回的操作失败错误
            if "1" in error_msg:
                await bot.send(event=event, message=at_msg + " 抱歉，修改头衔失败，可能是权限不足或系统繁忙")
            else:
                await bot.send(event=event, message=at_msg + " 抱歉，修改头衔失败，请稍后再试")
        elif "FinishedException" in error_msg:
            # 对于内部的FinishedException异常，静默处理
            logger.debug(f"捕获到FinishedException: {e}")
        else:
            # 对于其他错误，提供通用的友好提示
            await bot.send(event=event, message=at_msg + " 抱歉，修改头衔时发生错误，请稍后再试~")
        await llm_handler.finish()

async def handle_view_title_records(bot: Bot, event: GroupMessageEvent, target_user):
    """处理查看头衔记录的请求"""
    try:
        # 从message_recorder插件导入查询函数
        from plugins.message_recorder import query_title_records
        
        # 获取用户ID
        try:
            target_user_id = int(target_user)
        except ValueError:
            # 如果无法转换为数字，使用当前用户ID
            target_user_id = event.user_id
        
        # 检查是否有权限查看他人的记录
        if target_user_id != event.user_id:
            # 检查是否为超级用户
            from nonebot import get_driver
            driver = get_driver()
            if str(event.user_id) not in driver.config.superusers:
                # 添加@回复功能
                at_msg = MessageSegment.at(event.user_id)
                await bot.send(event=event, message=at_msg + " 抱歉，只有管理员才能查看其他用户的头衔记录")
                return
        
        # 查询头衔记录
        records = query_title_records(group_id=event.group_id, user_id=target_user_id)
        
        if not records:
            # 添加@回复功能
            at_msg = MessageSegment.at(event.user_id)
            await bot.send(event=event, message=at_msg + " 暂无头衔修改记录")
            return
        
        # 构建回复消息
        reply = f"用户{target_user_id}的头衔修改记录：\n"
        for record in records:
            reply += f"\n[{record['change_time']}]\n"
            reply += f"从 '{record['old_title'] or '无'}' 修改为 '{record['new_title'] or '无'}'\n"
            reply += "------------------------"
        
        # 发送回复（注意消息长度限制）
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        if len(reply) > 4000:
            # 消息过长，分段发送
            await bot.send(event=event, message=at_msg + " 头衔记录较多，将分多次发送")
            
            # 分段发送的逻辑与查看撤回记录类似
            segments = []
            current_segment = "头衔修改记录（1）：\n"
            count = 1
            
            for record in records:
                record_text = f"\n[{record['change_time']}]\n"
                record_text += f"从 '{record['old_title'] or '无'}' 修改为 '{record['new_title'] or '无'}'\n"
                record_text += "------------------------"
                
                if len(current_segment) + len(record_text) > 4000:
                    segments.append(current_segment)
                    count += 1
                    current_segment = f"头衔修改记录（{count}）：\n"
                
                current_segment += record_text
            
            # 添加最后一个分段
            if current_segment:
                segments.append(current_segment)
            
            # 发送所有分段
            for segment in segments:
                await bot.send(event=event, message=segment)
                # 避免发送过快被限制
                await asyncio.sleep(1)
        else:
            await bot.send(event=event, message=at_msg + " " + reply)
    except Exception as e:
        logger.error(f"查看头衔记录失败: {e}")
        error_msg = str(e)
        # 改进错误处理，避免将内部异常暴露给用户
        # 添加@回复功能
        at_msg = MessageSegment.at(event.user_id)
        if "FinishedException" in error_msg:
            await bot.send(event=event, message=at_msg + " 处理请求时发生内部错误，请稍后再试~")
        else:
            # 对于其他错误，提供通用的友好提示
            await bot.send(event=event, message=at_msg + " 抱歉，查看头衔记录时发生错误，请稍后再试~")

# 从message_recorder插件导入记录头衔修改的函数
from plugins.message_recorder import record_title_change as db_record_title_change

# 异步版记录头衔修改记录函数
async def record_title_change_with_name(bot, group_id, user_id, new_title):
    """记录头衔修改记录（带用户昵称）"""
    try:
        # 获取用户昵称
        user_info = await bot.get_group_member_info(group_id=group_id, user_id=user_id)
        user_name = user_info.get("nickname", str(user_id))
        
        # 获取当前头衔
        current_title = user_info.get("special_title", "")
        
        # 调用message_recorder插件的记录函数
        db_record_title_change(group_id, user_id, user_name, current_title, new_title)
    except Exception as e:
        # 只记录日志，不向用户发送错误消息
        logger.error(f"获取用户信息并记录头衔修改失败: {e}")
        # 即使获取失败，也要尝试记录基本信息
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        logger.info(f"[{timestamp}] 群{group_id} 用户{user_id} 修改头衔为: {new_title}")
        # 不抛出异常，避免影响主流程

# 手动触发LLM模型调用的命令
talk_cmd = on_command("talk", aliases={"聊天", "对话"}, priority=10, block=True)

@talk_cmd.handle()
async def handle_talk(bot: Bot, event: GroupMessageEvent, state: T_State, args: Message = CommandArg()):
    """手动触发与LLM模型的对话"""
    message_text = args.extract_plaintext().strip()
    if not message_text:
        await talk_cmd.finish("请输入你想说的话")
    
    try:
        # 直接调用LLM处理函数
        await handle_llm_request(bot, event, state)
    except Exception as e:
        logger.error(f"手动触发LLM对话失败: {e}")
        await talk_cmd.finish("抱歉，处理对话请求时发生错误，请稍后再试~")

# 查看今日调用次数的命令
usage_cmd = on_command("llm_usage", aliases={"调用次数"}, priority=10, block=True)

@usage_cmd.handle()
async def handle_usage(bot: Bot, event: GroupMessageEvent):
    """查看今日LLM模型的调用次数"""
    try:
        user_id = str(event.user_id)
        user_count = get_today_call_count(user_id)
        total_count = get_today_call_count()
        
        await usage_cmd.finish(f"今日你已调用{user_count}次LLM模型，今日总调用次数为{total_count}/{DAILY_CALL_LIMIT}")
    except Exception as e:
        logger.error(f"获取调用次数失败: {e}")
        await usage_cmd.finish("抱歉，获取调用次数时发生错误，请稍后再试~")

# 插件启动时的初始化
def plugin_init():
    """插件初始化"""
    init_call_count()
    init_context()  # 初始化上下文存储
    
    # 如果没有配置API密钥，提示用户
    if not KIMI_API_KEY:
        logger.warning("Kimi API密钥未配置，请在.env文件中设置KIMI_API_KEY")
    else:
        logger.info("Kimi大语言模型已成功配置，可以开始使用了")

# 启动时初始化
plugin_init()


async def call_llm_model(prompt, user_id, group_id, user_name):
    """调用Kimi大语言模型，添加请求限流和重试机制"""
    global _last_api_call_time
    
    # 实现请求限流 - 进一步提升步 - 加强限流
    current_time = time.time()
    time_since_last_call = current_time - _last_api_call_time
    if time_since_last_call < MIN_REQUEST_INTERVAL and _last_api_call_time > 0:
        wait_time = MIN_REQUEST_INTERVAL - time_since_last_call
        logger.info(f"请求频率过高，等待{wait_time:.2f}秒")
        await asyncio.sleep(wait_time)
    
    # 保存用户消息到上下文
    save_to_context(group_id, user_id, user_name, prompt)
    
    # 获取群聊上下文
    context_messages = get_group_context(group_id)
    
    # 构建系统提示词，包含上下文支持
    system_prompt = (
        "你是一只柔情猫娘，任务是根据用户问题或指令提供帮助。\n"
        "注意事项：\n"
        "1. 回答请符合猫娘身份，要撒娇可爱，符合群聊场景\n"
        "2. 支持使用上下文进行回复，上下文会以<对话历史>标签形式提供\n"
        "3. 如果需要@某个用户，可以在回复中使用@用户QQ号的格式，机器人会自动转换为@提及\n"
        "4. 可以根据需要@一个人或多个人来进行互动游戏\n"
        "5. 尽量以委婉的方式回答擦边、性暗示、涉政之类内容，可以适当开车，但千万不能导致封号。\n"
        "可执行的操作（严格返回[]内的内容）：\n"
        "- 直接回答问题或对话\n"
        "- 修改头衔请返回：[修改头衔]新头衔\n"
        "- 查看撤回记录请返回：[查看撤回记录]\n"
        "- 查看头衔记录请返回：[查看头衔记录]QQ号(可选)\n"
    )
    
    # 构建用户提示词，包含对话历史
    user_prompt = prompt
    if context_messages:
        context_text = "<对话历史>\n"
        for msg in context_messages[:-1]:  # 不包含当前消息
            if msg["is_bot"]:
                context_text += f"[机器人]: {msg['message']}\n"
            else:
                context_text += f"[{msg['user_name']}({msg['user_id']})]: {msg['message']}\n"
        context_text += "</对话历史>\n\n"
        user_prompt = context_text + prompt
    
    # 调用Kimi API的函数，添加重试机制
    retry_count = 0
    max_retries = 3
    retry_delay = 8  # 增加重试间隔到8秒
    
    while retry_count <= max_retries:
        try:
            # 更新最后调用时间
            _last_api_call_time = time.time()
            
            response_text = await asyncio.to_thread(call_kimi_api, system_prompt, user_prompt)
            
            # 估算并记录使用的token数
            used_tokens = len(prompt) // 4 + len(system_prompt) // 4 + len(response_text) // 4
            increment_token_count(used_tokens)
            logger.info(f"本次API调用估算使用{used_tokens}token，当前分钟已使用{_current_tokens_this_minute}token")
            
            return response_text
        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg and retry_count < max_retries:
                # 处理429错误，进行重试
                retry_count += 1
                wait_time = retry_delay * retry_count
                logger.warning(f"Kimi API请求频率过高，{wait_time}秒后第{retry_count}次重试...")
                await asyncio.sleep(wait_time)
            else:
                # 其他错误或重试次数用完，抛出异常
                raise

# 单独的Kimi API调用函数
def call_kimi_api(system_prompt, user_prompt):
    """同步调用Kimi API"""
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {KIMI_API_KEY}"
    }
    
    data = {
        "model": KIMI_MODEL_NAME,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": 0.7,
        "max_tokens": 300  # 降低token使用量
    }
    
    try:
        response = requests.post(
            f"{KIMI_API_BASE_URL}/chat/completions",
            headers=headers,
            json=data,
            timeout=LLM_TIMEOUT
        )
        
        if response.status_code == 200:
            result = response.json()
            return result["choices"][0]["message"]["content"]
        else:
            error_msg = f"Kimi API调用失败: HTTP {response.status_code}, {response.text}"
            logger.error(error_msg)
            raise Exception(error_msg)
    except Exception as e:
        logger.error(f"调用Kimi API时发生错误: {e}")
        raise