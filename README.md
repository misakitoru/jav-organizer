# JavTurbo 自动化整理器

## 功能
- 监控 A 文件夹，自动触发 JavTurbo 刮削到 B
- 监控 B 文件夹，按 NFO 中的 studio + 映射表分类到 C
- 图形界面配置路径和映射表
- 支持开机自启

## 使用方法
1. 安装依赖：`pip install -r requirements.txt`
2. 运行：`python jav_organizer.py`
3. 配置 A、B、C 路径和 JavTurbo.exe 路径
4. 在「工作室映射」中添加映射规则
5. 点击「开始监控」

## 说明
当前为框架版本，核心监控和自动化逻辑已预留接口，可根据实际按钮识别结果继续完善。
