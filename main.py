from PySide6 import QtCore
from PySide6.QtCore import Qt, QThread, Signal, QPoint
from PySide6.QtWidgets import (QApplication, QWidget, QFileDialog, QMessageBox,
                               QGroupBox, QDialog, QLabel, QVBoxLayout, QScrollArea,
                               QTextEdit, QHBoxLayout, QSizePolicy, QListWidget,
                               QListWidgetItem, QMenu)
from PySide6.QtGui import (QColor, QDragEnterEvent, QDropEvent, QPixmap, QImage,
                           QImageReader, QTextDocument, QPainter, QGuiApplication, QAction)
from qfluentwidgets import PushButton, TextBrowser, PlainTextEdit
import subprocess
import sys
import os
import tempfile
import zipfile
import time
import binascii
import shutil
import struct
import io
import contextlib
import re
import zlib
import itertools
import argparse
import textwrap
import hashlib
from io import BytesIO
from ui.Ui_main import Ui_Form
from PIL import Image
import libnum
from tqdm import trange
import threading


class CommandThread(QThread):
    """用于在后台线程中执行命令的类"""
    output_signal = Signal(str)  # 用于发送命令输出的信号

    def __init__(self, command):
        super().__init__()
        self.command = command
        self._is_running = True
        self.temp_file = None
        self.process = None  # 保存子进程引用

    def set_temp_file(self, file_path):
        """设置临时文件路径，线程结束后删除"""
        self.temp_file = file_path

    def run(self):
        """执行命令并捕获输出"""
        try:
            self.process = subprocess.Popen(
                self.command,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace'
            )

            while self._is_running:
                output = self.process.stdout.readline()
                if output == '' and self.process.poll() is not None:
                    break
                if output:
                    self.output_signal.emit(output.strip())

            # 确保获取所有剩余输出
            remaining_output = self.process.communicate()[0]
            if remaining_output:
                self.output_signal.emit(remaining_output.strip())

        except Exception as e:
            self.output_signal.emit(f"命令执行出错: {str(e)}")
        finally:
            # 清理临时文件
            if self.temp_file and os.path.exists(self.temp_file):
                try:
                    os.remove(self.temp_file)
                except Exception as e:
                    self.output_signal.emit(f"删除临时文件失败: {str(e)}")

    def stop(self):
        """停止命令执行"""
        self._is_running = False
        if self.process:
            self.process.terminate()  # 先尝试正常终止
            try:
                self.process.wait(2)  # 等待2秒
            except subprocess.TimeoutExpired:
                self.process.kill()  # 如果超时则强制终止


class FlagDisplayDialog(QDialog):
    """用于显示flag的对话框框"""
    def __init__(self, flag_content, parent=None):
        super().__init__(parent)
        self.setWindowTitle("flag预览窗口")
        self.setMinimumSize(600, 300)

        self.setStyleSheet("""
            QDialog {
                background-color: rgb(35, 35, 35);
            }
            QLabel {
                color: white;
                font-size: 12pt;
            }
            QTextEdit {
                background-color: rgb(45, 45, 45);
                color: white;
                font-family: Consolas;
                font-size: 12pt;
                border: 1px solid rgb(100, 100, 100);
                padding: 10px;
            }
        """)

        layout = QVBoxLayout(self)

        label = QLabel("发现内容:")
        layout.addWidget(label)

        self.text_edit = QTextEdit()
        self.text_edit.setPlainText(flag_content)
        self.text_edit.setReadOnly(True)
        layout.addWidget(self.text_edit)

        button_layout = QHBoxLayout()

        copy_button = PushButton("复制")
        copy_button.clicked.connect(self.copy_flag)
        button_layout.addWidget(copy_button)

        close_button = PushButton("关闭")
        close_button.clicked.connect(self.close)
        button_layout.addWidget(close_button)

        layout.addLayout(button_layout)

    def copy_flag(self):
        clipboard = QGuiApplication.clipboard()
        clipboard.setText(self.text_edit.toPlainText())
        QMessageBox.information(self, "成功", "已复制到剪贴板")


class FullImageViewer(QDialog):
    """完整图片查看器"""

    def __init__(self, image_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("完整图片查看")
        self.setMinimumSize(800, 600)

        self.image_path = image_path
        self.setStyleSheet("""
            QDialog {
                background-color: rgb(35, 35, 35);
            }
            QLabel {
                color: white;
            }
        """)

        self.layout = QVBoxLayout(self)

        # 创建滚动区域
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)

        # 创建图片标签
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)

        # 加载图片
        self.load_image()

        # 将图片标签放入滚动区域
        self.scroll_area.setWidget(self.image_label)
        self.layout.addWidget(self.scroll_area)

        # 添加底部按钮
        self.button_layout = QHBoxLayout()
        self.save_button = PushButton("保存图片")
        self.save_button.clicked.connect(self.save_image)
        self.button_layout.addWidget(self.save_button)

        self.close_button = PushButton("关闭")
        self.close_button.clicked.connect(self.close)
        self.button_layout.addWidget(self.close_button)

        self.layout.addLayout(self.button_layout)

        # 设置窗口大小
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(screen.width() - 100, self.pixmap.width() + 50),
                    min(screen.height() - 100, self.pixmap.height() + 100))

    def load_image(self):
        """加载图片并检查底部内容"""
        try:
            # 使用PIL加载图片以确保完整加载
            pil_img = Image.open(self.image_path)
            if pil_img.mode != 'RGBA':
                pil_img = pil_img.convert('RGBA')

            # 检查图片高度
            height = pil_img.height
            if height > 2000:
                QMessageBox.information(self, "提示", "图片高度超过2000像素，可能需要滚动查看完整内容")

            # 检查底部100像素区域是否有内容
            bottom_region = pil_img.crop((0, max(0, height - 100), pil_img.width, height))
            has_content = False
            for pixel in bottom_region.getdata():
                if pixel[3] != 0:  # 检查alpha通道
                    has_content = True
                    break

            if has_content:
                QMessageBox.information(self, "提示", "底部区域可能藏有内容，疑似检测到相关信息。若需进行细致分析，建议保存后再进行查看")

            # 转换为Qt图像
            data = pil_img.tobytes("raw", "RGBA")
            qimage = QImage(data, pil_img.width, pil_img.height, QImage.Format_RGBA8888)
            self.pixmap = QPixmap.fromImage(qimage)

        except Exception as e:
            print(f"使用PIL加载图片失败: {str(e)}")
            # 回退到Qt原生方法
            try:
                self.pixmap = QPixmap(self.image_path)
                if self.pixmap.isNull():
                    raise ValueError("无法加载图片")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"加载图片失败: {str(e)}")
                self.close()
                return

        self.image_label.setPixmap(self.pixmap)
        self.image_label.adjustSize()

    def save_image(self):
        """保存图片"""
        file_path, _ = QFileDialog.getSaveFileName(
            self, "保存图片", "", "PNG图片 (*.png);;JPEG图片 (*.jpg *.jpeg);;所有文件 (*)"
        )

        if file_path:
            try:
                if file_path.lower().endswith(('.jpg', '.jpeg')):
                    self.pixmap.save(file_path, 'JPEG', quality=90)
                else:
                    # 默认保存为PNG
                    if not file_path.lower().endswith('.png'):
                        file_path += '.png'
                    self.pixmap.save(file_path, 'PNG')

                QMessageBox.information(self, "成功", f"图片已保存到: {file_path}")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"保存图片失败: {str(e)}")


class FilePreviewWindow(QDialog):
    """文件预览窗口（带CRC错误特殊处理和内容拖动功能）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("文件预览")
        self.setMinimumSize(600, 500)
        self.setStyleSheet("""
            QDialog {
                background-color: rgb(35, 35, 35);
            }
            QLabel {
                color: white;
                font-family: Arial;
                font-size: 12pt;
            }
        """)

        self.layout = QVBoxLayout(self)
        self.current_image = None
        self.temp_files = []  # 用于保存临时修复的文件

        self.status_label = QLabel()
        self.status_label.setAlignment(Qt.AlignCenter)
        self.layout.addWidget(self.status_label)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet("""
            QScrollArea {
                border: none;
            }
            QScrollBar:vertical, QScrollBar:horizontal {
                background: rgb(45, 45, 45);
                border: none;
            }
            QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
                background: rgb(100, 100, 100);
                border-radius: 4px;
            }
            QScrollBar::add-line, QScrollBar::sub-line {
                background: none;
            }
        """)

        self.text_edit = QTextEdit()
        self.text_edit.setReadOnly(True)
        self.text_edit.setStyleSheet("""
            QTextEdit {
                background-color: rgb(45, 45, 45);
                color: white;
                font-family: Consolas;
                font-size: 10pt;
                border: none;
                padding: 10px;
            }
        """)

        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet("QLabel { padding: 20px; }")

        self.content_stack = QWidget()
        self.stack_layout = QVBoxLayout(self.content_stack)
        self.stack_layout.addWidget(self.text_edit)
        self.stack_layout.addWidget(self.image_label)
        self.stack_layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area.setWidget(self.content_stack)
        self.layout.addWidget(self.scroll_area)

        # 添加完整显示按钮
        self.full_view_button = PushButton("完整显示")
        self.full_view_button.setMinimumHeight(35)
        self.full_view_button.setProperty("fullViewButton", "true")
        self.full_view_button.setStyleSheet("""
            QPushButton[fullViewButton="true"] {
                background-color: rgb(255, 105, 180);
                color: white;
                border-radius: 5px;
                border: none;
                padding: 10px;
                font-size: 10pt;
                font-weight: bold;
            }
            QPushButton[fullViewButton="true"]:hover {
                background-color: rgb(255, 130, 200);
            }
            QPushButton[fullViewButton="true"]:pressed {
                background-color: rgb(220, 80, 150);
            }
        """)
        self.full_view_button.clicked.connect(self.show_full_content)
        self.layout.addWidget(self.full_view_button)

        # 拖动相关变量
        self.is_dragging = False
        self.last_pos = QPoint()

        # 启用鼠标事件
        self.content_stack.setMouseTracking(True)
        self.scroll_area.viewport().setMouseTracking(True)
        self.scroll_area.viewport().setCursor(Qt.OpenHandCursor)

        self.setup_context_menus()

    def show_full_content(self):
        """显示完整内容（图片或文本）"""
        if self.current_image:
            self.show_full_image()
        else:
            self.show_full_text()

    def show_full_text(self):
        """显示完整文本内容"""
        try:
            if not hasattr(self, 'current_file_path'):
                return

            with open(self.current_file_path, 'r', encoding='utf-8', errors='replace') as f:
                full_text = f.read()

            dialog = QDialog(self)
            dialog.setWindowTitle("完整文本内容")
            dialog.setMinimumSize(800, 600)
            dialog.setStyleSheet("""
                QDialog {
                    background-color: rgb(35, 35, 35);
                }
                QTextEdit {
                    background-color: rgb(45, 45, 45);
                    color: white;
                    font-family: Consolas;
                    font-size: 10pt;
                    border: none;
                    padding: 10px;
                }
            """)

            layout = QVBoxLayout(dialog)

            # 创建滚动区域
            scroll_area = QScrollArea()
            scroll_area.setWidgetResizable(True)

            # 创建文本编辑框
            text_edit = QTextEdit()
            text_edit.setReadOnly(True)
            text_edit.setPlainText(full_text)

            # 将文本编辑框放入滚动区域
            scroll_area.setWidget(text_edit)
            layout.addWidget(scroll_area)

            # 添加关闭按钮
            close_button = PushButton("关闭")
            close_button.clicked.connect(dialog.close)
            layout.addWidget(close_button)

            dialog.exec()

        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法显示完整文本: {str(e)}")

    def show_full_image(self):
        """显示完整图片"""
        if not self.current_image:
            return

        temp_file = os.path.join(tempfile.gettempdir(), f"preview_{int(time.time())}.png")
        self.current_image.save(temp_file)

        viewer = FullImageViewer(temp_file, self)
        viewer.exec()

        try:
            os.remove(temp_file)
        except:
            pass

    def mousePressEvent(self, event):
        """处理鼠标按下事件，开始拖动"""
        if event.button() == Qt.LeftButton:
            self.is_dragging = True
            self.last_pos = event.globalPosition().toPoint()
            self.scroll_area.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event):
        """处理鼠标移动事件，更新滚动条位置"""
        if self.is_dragging:
            current_pos = event.globalPosition().toPoint()
            delta = current_pos - self.last_pos

            # 更新滚动条位置
            vertical_scroll = self.scroll_area.verticalScrollBar()
            horizontal_scroll = self.scroll_area.horizontalScrollBar()

            vertical_scroll.setValue(vertical_scroll.value() - delta.y())
            horizontal_scroll.setValue(horizontal_scroll.value() - delta.x())

            self.last_pos = current_pos
            event.accept()

    def mouseReleaseEvent(self, event):
        """处理鼠标释放事件，结束拖动"""
        if event.button() == Qt.LeftButton:
            self.is_dragging = False
            self.scroll_area.viewport().setCursor(Qt.OpenHandCursor)
            event.accept()

    def setup_context_menus(self):
        self.text_edit.setContextMenuPolicy(Qt.CustomContextMenu)
        self.text_edit.customContextMenuRequested.connect(self.show_text_context_menu)
        self.image_label.setContextMenuPolicy(Qt.CustomContextMenu)
        self.image_label.customContextMenuRequested.connect(self.show_image_context_menu)

    def show_text_context_menu(self, pos):
        menu = self.text_edit.createStandardContextMenu()
        select_all = QAction("全选", self)
        select_all.triggered.connect(self.text_edit.selectAll)
        menu.insertAction(menu.actions()[0], select_all)
        copy_action = QAction("复制", self)
        copy_action.triggered.connect(self.text_edit.copy)
        menu.insertAction(menu.actions()[1], copy_action)
        menu.exec(self.text_edit.mapToGlobal(pos))

    def show_image_context_menu(self, pos):
        if not self.current_image:
            return
        menu = QMenu()
        copy_action = QAction("复制图片", self)
        copy_action.triggered.connect(self.copy_image_to_clipboard)

        full_view_action = QAction("完整显示", self)
        full_view_action.triggered.connect(self.show_full_image)
        menu.addAction(full_view_action)

        save_action = QAction("保存图片", self)
        save_action.triggered.connect(self.save_current_image)
        menu.addAction(save_action)

        menu.addAction(copy_action)
        menu.exec(self.image_label.mapToGlobal(pos))

    def save_current_image(self):
        """保存当前图片"""
        if not self.current_image:
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, "保存图片", "", "PNG图片 (*.png);;JPEG图片 (*.jpg *.jpeg);;所有文件 (*)"
        )

        if file_path:
            try:
                if file_path.lower().endswith(('.jpg', '.jpeg')):
                    self.current_image.save(file_path, 'JPEG', quality=90)
                else:
                    # 默认保存为PNG
                    if not file_path.lower().endswith('.png'):
                        file_path += '.png'
                    self.current_image.save(file_path, 'PNG')

                QMessageBox.information(self, "成功", f"图片已保存到: {file_path}")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"保存图片失败: {str(e)}")

    def copy_image_to_clipboard(self):
        if self.current_image:
            clipboard = QGuiApplication.clipboard()
            clipboard.setImage(self.current_image)

    def find_jpeg_height_pos(self, data: bytes) -> int:
        """查找 JPG 文件中高度字段的位置"""
        i = 0
        while i < len(data) - 9:
            if data[i] == 0xFF and data[i + 1] in [0xC0, 0xC1, 0xC2]:
                return i + 5
            i += 1
        return None

    def modify_height_at_pos(self, data: bytes, pos: int, new_height: int) -> bytes:
        """在指定位置修改高度"""
        height_bytes = new_height.to_bytes(2, 'big')
        modified_data = bytearray(data)
        modified_data[pos] = height_bytes[0]
        modified_data[pos + 1] = height_bytes[1]
        return bytes(modified_data)

    def double_height_and_save(self, file_path: str, output_path: str) -> bool:
        """将 JPG 文件高度翻倍并保存到输出路径"""
        try:
            with open(file_path, 'rb') as f:
                data = f.read()

            pos = self.find_jpeg_height_pos(data)
            if pos is None:
                self.text_edit.append("❌ 找不到高度字段位置，无法修改")
                return False

            # 读取原高度
            old_height = int.from_bytes(data[pos:pos + 2], 'big')
            new_height = old_height * 2

            if new_height > 65535:
                self.text_edit.append("❌ 新高度超过 JPEG 最大值 (65535)")
                return False

            self.text_edit.append(f"原高度: {old_height} → 放大两倍为: {new_height}")

            # 修改高度
            new_data = self.modify_height_at_pos(data, pos, new_height)

            with open(output_path, 'wb') as f:
                f.write(new_data)

            self.text_edit.append(f"✅ 高度已修改并保存至: {output_path}")
            return True

        except Exception as e:
            self.text_edit.append(f"❌ 修改高度失败: {str(e)}")
            return False

    def check_image_dimensions(self, image_path: str) -> tuple:
        """检查 JPG 文件的实际宽高与元数据宽高"""
        try:
            with Image.open(image_path) as img:
                width, height = img.size
                self.text_edit.append(f"图片的实际宽高: {width}x{height}")

                # 使用 exiftool 获取元数据中的宽高
                result = subprocess.run(
                    ["exiftool", "-ImageWidth", "-ImageHeight", image_path],
                    capture_output=True, text=True
                )
                exif_data = result.stdout
                self.text_edit.append("元数据中的宽高信息:")
                self.text_edit.append(exif_data)

                # 检查元数据和实际宽高是否一致
                if f"Image Width  : {width}" in exif_data and f"Image Height : {height}" in exif_data:
                    self.text_edit.append("元数据与实际宽高一致，图片未被修改。")
                    return True, width, height
                else:
                    self.text_edit.append("元数据与实际宽高不一致，图片可能被修改过。")
                    return False, width, height

        except Exception as e:
            self.text_edit.append(f"发生错误: {str(e)}")
            return False, 0, 0

    def preview_file(self, file_path):
        try:
            self.text_edit.clear()
            self.image_label.clear()
            self.status_label.clear()
            self.current_image = None

            if not os.path.exists(file_path):
                raise FileNotFoundError(f"文件不存在: {file_path}")

            file_size = os.path.getsize(file_path)
            if file_size > 10 * 1024 * 1024:
                raise ValueError("文件过大，请直接查看")

            ext = os.path.splitext(file_path)[1].lower()
            supported_image = ('.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp')
            supported_text = ('.txt', '.csv', '.xml', '.json', '.html', '.htm', '.docx', '.doc')

            if ext in supported_image:
                self.preview_image(file_path)
                self.text_edit.hide()
                self.image_label.show()
                self.full_view_button.setText("完整显示图片")
            elif ext in supported_text:
                self.preview_text(file_path)
                self.image_label.hide()
                self.text_edit.show()
                self.full_view_button.setText("完整显示文本")
                self.current_file_path = file_path  # 保存文件路径用于完整显示
            else:
                QMessageBox.warning(
                    self,
                    "不支持的文件格式",
                    f"不支持预览 {ext} 格式的文件",
                    QMessageBox.Ok
                )
                self.close()
                return

            self.status_label.setText(f"正在预览: {os.path.basename(file_path)}")
            self.status_label.setStyleSheet("color: cyan;")

        except Exception as e:
            self.show_error(f"预览失败: {str(e)}")

    def check_png_with_pngcheck(self, file_path):
        """使用pngcheck工具检查PNG文件完整性"""
        try:
            # 尝试在系统路径中查找pngcheck
            pngcheck_path = None
            possible_paths = [
                "pngcheck-2.3.0\\pngcheck.exe",
                "C:\\Program Files\\pngcheck\\pngcheck.exe",
                "C:\\Program Files (x86)\\pngcheck\\pngcheck.exe",
                os.path.join(os.environ.get("ProgramFiles", ""), "pngcheck", "pngcheck.exe"),
                os.path.join(os.environ.get("ProgramFiles(x86)", ""), "pngcheck", "pngcheck.exe"),
            ]

            for path in possible_paths:
                if os.path.exists(path):
                    pngcheck_path = path
                    break

            if not pngcheck_path:
                # 尝试使用where命令查找
                try:
                    result = subprocess.run(["where", "pngcheck"], capture_output=True, text=True)
                    if result.returncode == 0:
                        pngcheck_path = result.stdout.strip()
                except:
                    pass

            if not pngcheck_path:
                return None, "未找到pngcheck工具，尝试手动检测"

            # 运行pngcheck
            result = subprocess.run([pngcheck_path, "-v", file_path],
                                    capture_output=True, text=True)

            output = result.stdout + result.stderr

            if "CRC error in chunk IHDR" in output:
                return False, "IHDR块CRC校验失败"
            elif "CRC error in chunk PLTE" in output:
                return False, "PLTE块CRC校验失败"
            elif "ERRORS DETECTED" in output:
                return False, "PNG文件存在未知错误"

            return True, "PNG文件完整"

        except Exception as e:
            return None, f"pngcheck执行出错: {str(e)}"

    def _manual_png_check(self, file_path):
        """手动解析PNG文件检测错误（当pngcheck不可用时）"""
        try:
            with open(file_path, 'rb') as f:
                data = f.read()

            # 检查PNG文件头
            if not data.startswith(b'\x89PNG\r\n\x1a\n'):
                return False, "不是有效的PNG文件"

            # 检查IHDR块
            ihdr_pos = data.find(b'IHDR')
            if ihdr_pos == -1:
                return False, "缺少IHDR块"

            ihdr_start = ihdr_pos - 4
            ihdr_len = struct.unpack('>I', data[ihdr_start:ihdr_start + 4])[0]
            ihdr_end = ihdr_start + 4 + 4 + ihdr_len + 4

            # 计算IHDR CRC
            ihdr_data = data[ihdr_start + 8:ihdr_end - 4]
            ihdr_crc = zlib.crc32(data[ihdr_start + 4:ihdr_end - 4]) & 0xffffffff
            stored_ihdr_crc = struct.unpack('>I', data[ihdr_end - 4:ihdr_end])[0]

            if ihdr_crc != stored_ihdr_crc:
                return False, "IHDR块CRC校验失败"

            # 检查PLTE块
            plte_pos = data.find(b'PLTE')
            if plte_pos != -1:
                plte_start = plte_pos - 4
                plte_len = struct.unpack('>I', data[plte_start:plte_start + 4])[0]
                plte_end = plte_start + 4 + 4 + plte_len + 4

                # 计算PLTE CRC
                plte_data = data[plte_start + 8:plte_end - 4]
                plte_crc = zlib.crc32(data[plte_start + 4:plte_end - 4]) & 0xffffffff
                stored_plte_crc = struct.unpack('>I', data[plte_end - 4:plte_end])[0]

                if plte_crc != stored_plte_crc:
                    return False, "PLTE块CRC校验失败"

            return True, "PNG文件完整"

        except Exception as e:
            return None, f"手动解析PNG文件出错: {str(e)}"

    def preview_image(self, file_path):
        """改进的图像预览方法，带有CRC错误检测和自动修复"""
        try:
            # 先检查是否是PNG文件
            with open(file_path, 'rb') as f:
                header = f.read(8)
                if header != b'\x89PNG\r\n\x1a\n':
                    # 检查是否是JPG文件
                    if header.startswith(b'\xFF\xD8'):
                        self.preview_jpg(file_path)
                        return
                    raise ValueError("不是有效的PNG文件")


            # 使用pngcheck检测PNG完整性
            pngcheck_result, pngcheck_msg = self.check_png_with_pngcheck(file_path)

            self.text_edit.show()
            self.image_label.hide()

            output = f"文件分析: {os.path.basename(file_path)}\n\n"
            output += f"检测结果: {pngcheck_msg}\n\n"

            lsb_result = self.analyze_lsb_steg(file_path)
            if lsb_result:
                output += "\nLSB隐写分析结果:\n"
                output += lsb_result + "\n"
            # 添加LSB隐写分析
            lsb_result = self.analyze_lsb_steg(file_path)
            if lsb_result:
                output += "\nLSB隐写分析结果:\n"
                output += lsb_result + "\n"
            # 添加PNG特殊序列分析
            png_analysis = self.analyze_png_special_sequences(file_path)
            if png_analysis:
                output += "\nPNG特殊序列分析:\n"
                output += png_analysis + "\n"

            if pngcheck_result is False:
                output += "检测到PNG文件错误，正在尝试修复...\n\n"

                # 检查具体错误类型
                if "IHDR块CRC校验失败" in pngcheck_msg:
                    output += self._handle_ihdr_crc_error(file_path)
                elif "PLTE块CRC校验失败" in pngcheck_msg:
                    output += self._handle_plte_crc_error(file_path)
                else:
                    output += "无法自动修复此类PNG错误\n"

                # 尝试加载修复后的图像
                if self.temp_files:
                    last_fixed_file = self.temp_files[-1]
                    try:
                        pixmap = QPixmap(last_fixed_file)
                        if not pixmap.isNull():
                            self.image_label.show()
                            self._display_image(pixmap, last_fixed_file)
                            output += f"\n✓ 已成功加载修复后的图像"
                    except Exception as e:
                        output += f"\n✗ 加载修复后的图像失败: {str(e)}"
            else:
                # 如果没有错误，直接显示图像
                try:
                    pixmap = QPixmap(file_path)
                    if not pixmap.isNull():
                        self.image_label.show()
                        self._display_image(pixmap, file_path)
                        output += "PNG文件正常，已加载图像"
                    else:
                        output += "✗ 无法加载图像（未知错误）"
                except Exception as e:
                    output += f"✗ 图像加载失败: {str(e)}"

            self.text_edit.setText(output)

        except Exception as e:
            self.show_error(f"无法加载图像: {str(e)}")

    def preview_jpg(self, file_path):
        """预览JPG文件并检查高度问题和尾部数据"""
        try:
            final_file_path = file_path

            # 创建临时输入文件
            with tempfile.NamedTemporaryFile(suffix='.jpg', delete=False) as temp_input:
                self.temp_files.append(temp_input.name)
                shutil.copy(file_path, temp_input.name)

                # 检查宽高
                is_consistent, width, height = self.check_image_dimensions(temp_input.name)

                if not is_consistent:
                    # 元数据与实际宽高不一致，尝试翻倍高度
                    with tempfile.NamedTemporaryFile(suffix='.jpg', delete=False) as temp_output:
                        self.temp_files.append(temp_output.name)
                        if self.double_height_and_save(temp_input.name, temp_output.name):
                            final_file_path = temp_output.name
                        else:
                            self.text_edit.append("⚠️ 使用原始文件进行预览")
                            final_file_path = temp_input.name
                else:
                    final_file_path = temp_input.name

            # 检查尾部数据
            trailing_data_result = self.analyze_jpg_trailing_data(final_file_path)
            self.text_edit.append("\n" + trailing_data_result)

            # 加载图像进行预览
            reader = QImageReader(final_file_path)
            reader.setAutoTransform(True)

            max_size = 1600
            if reader.size().width() > max_size or reader.size().height() > max_size:
                reader.setScaledSize(reader.size().scaled(
                    max_size, max_size, Qt.KeepAspectRatio))

            self.current_image = reader.read()
            if self.current_image.isNull():
                raise ValueError(reader.errorString())

            pixmap = QPixmap.fromImage(self.current_image)
            self.image_label.setPixmap(pixmap)
            self.image_label.adjustSize()

            info = f"尺寸: {self.current_image.width()}x{self.current_image.height()} 格式: {reader.format()}"
            self.status_label.setText(info)

        except Exception as e:
            self.show_error(f"无法加载JPG图片: {str(e)}")

    def _handle_plte_crc_error(self, file_path):
        """增强的PLTE CRC错误处理方法，同时输出到界面和临时文件"""
        try:
            with open(file_path, 'rb') as f:
                data = f.read()

            # 验证PNG文件头
            if not data.startswith(b'\x89PNG\r\n\x1a\n'):
                return "错误：不是有效的PNG文件"

            # 查找PLTE块
            plte_pos = data.find(b'PLTE')
            if plte_pos == -1:
                return "错误：未找到PLTE块"

            # 提取PLTE块数据
            plte_start = plte_pos - 4
            plte_len = struct.unpack('>I', data[plte_start:plte_start + 4])[0]
            plte_data = data[plte_start + 8:plte_start + 8 + plte_len]

            # 准备输出内容
            output = "PLTE CRC错误分析结果:\n\n"
            output += f"PLTE块长度: {plte_len}字节\n"

            # 1. 原始数据十六进制预览
            hex_preview = ' '.join(f'{b:02x}' for b in plte_data[:32])
            output += f"\n[十六进制预览]\n前32字节: {hex_preview}...\n"

            # 2. 奇偶位提取（原方法）
            binary_str = ''.join('1' if byte % 2 else '0' for byte in plte_data)
            bytes_data = bytearray(int(binary_str[i:i + 8], 2) for i in range(0, len(binary_str), 8))
            decoded_text = bytes_data.decode('latin1')

            output += "\n[奇偶位提取]\n"
            output += f"提取结果(repr): {repr(decoded_text[:100])}...\n"

            # 搜索ctf或flag，忽略大小写
            flag_match = re.search(r'(ctf|flag)\{.*?\}', decoded_text, re.IGNORECASE)
            if flag_match:
                # 创建并显示flag对话框
                flag_dialog = FlagDisplayDialog(flag_match.group(), self)
                flag_dialog.exec()

                output += f"\n✅ 发现flag/ctf: {flag_match.group()}\n"
                self.status_label.setText(f"发现flag/ctf: {flag_match.group()}")
                self.status_label.setStyleSheet("color: lime; font-weight: bold;")
            else:
                output += "❌ 未通过奇偶位提取发现flag/ctf\n"

            # 3. 创建临时文件保存完整结果
            temp_file = os.path.join(tempfile.gettempdir(),
                                     f"plte_analysis_{os.path.basename(file_path)}.txt")

            with open(temp_file, 'w', encoding='utf-8') as f:
                # 写入更详细的内容到文件
                f.write("=== 完整的PLTE块分析结果 ===\n")
                f.write(f"文件: {file_path}\n")
                f.write(f"PLTE块长度: {plte_len}字节\n\n")

                f.write("[完整的十六进制转储]\n")
                for i in range(0, len(plte_data), 16):
                    chunk = plte_data[i:i + 16]
                    hex_str = ' '.join(f'{b:02x}' for b in chunk)
                    ascii_str = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in chunk)
                    f.write(f"{i:04x}: {hex_str.ljust(47)}  {ascii_str}\n")

                f.write("\n[完整的奇偶位提取结果]\n")
                f.write(decoded_text)

                if flag_match:
                    f.write("\n\n=== 发现的flag ===\n")
                    f.write(flag_match.group())

            self.temp_files.append(temp_file)
            output += f"\n\n完整分析结果已保存到:\n{temp_file}"

            # 提示用户文件保存位置
            QMessageBox.information(self, "分析结果保存", f"PLTE分析结果已保存到:\n{temp_file}")

            return output

        except Exception as e:
            return f"处理PLTE错误时出错: {str(e)}"

    def _handle_ihdr_crc_error(self, file_path):
        """处理IHDR CRC错误 - 爆破宽高（优化版本）"""
        try:
            with open(file_path, 'rb') as f:
                bin_data = f.read()

            original_crc32 = int.from_bytes(bin_data[29:33], 'big')
            output = "IHDR CRC错误处理:\n\n"

            output += "正在尝试爆破宽高...\n"

            found = False
            for i, j in itertools.product(range(1, 4096), range(1, 4096)):  # 合理范围
                data = bin_data[12:16] + struct.pack('>I', i) + struct.pack('>I', j) + bin_data[24:29]
                crc32 = zlib.crc32(data)
                if crc32 == original_crc32:
                    output += f"\n✅ 爆破成功!\n"
                    output += f"宽度: {i} (0x{i:04x})\n"
                    output += f"高度: {j} (0x{j:04x})\n"

                    # 替换宽高并生成新文件
                    fixed_data = bin_data[:16] + struct.pack('>I', i) + struct.pack('>I', j) + bin_data[24:]
                    fixed_path = os.path.join(tempfile.gettempdir(), f"fixed_{os.path.basename(file_path)}")
                    with open(fixed_path, 'wb') as f:
                        f.write(fixed_data)

                    check_result, check_msg = self.check_png_with_pngcheck(fixed_path)
                    if check_result:
                        output += f"\n✅ 修复成功，图像已保存为:\n{fixed_path}"
                        self.temp_files.append(fixed_path)
                    else:
                        output += f"\n⚠️ 图像宽高修复成功但加载失败: {check_msg}"

                    found = True
                    break

            if not found:
                output += "\n❌ 未在爆破范围内找到正确宽高"

            return output

        except Exception as e:
            return f"处理IHDR CRC错误失败: {str(e)}"

    # 修改 analyze_lsb_steg 方法
    def analyze_lsb_steg(self, image_path):
        """分析PNG图像的LSB隐写"""
        try:
            im = Image.open(image_path)
            width, height = im.size
            binary_data = ""
            count = 0
            max_length = 1000  # 限制最大分析长度

            for h in range(height):
                for w in range(width):
                    pixel = im.getpixel((w, h))
                    for color in pixel[:3]:  # 只处理RGB三个通道
                        binary_data += str(color & 1)  # 提取最低位
                        count += 1
                        if count == max_length * 8:
                            break
                    if count == max_length * 8:
                        break
                if count == max_length * 8:
                    break

            # 将二进制数据转换为字符串
            decoded_text = ''.join(chr(int(binary_data[i:i + 8], 2)) for i in range(0, len(binary_data), 8))

            result_text = ""
            flag_match = re.search(r'(flag|ctf)\{.*?\}', decoded_text, re.IGNORECASE)

            # 检查敏感信息
            sensitive_info = []
            sensitive_matches = re.finditer(r'(password|key|secret|token)[:=]?\s*([^\s]+)', decoded_text, re.IGNORECASE)
            for match in sensitive_matches:
                sensitive_info.append(f"{match.group(1)}: {match.group(2)}")

            if flag_match:
                result_text = f"📝 LSB隐写分析发现flag:\n\n{flag_match.group()}\n"
            if sensitive_info:
                result_text += "\n📝 LSB隐写分析发现敏感信息:\n" + "\n".join(sensitive_info) + "\n"

            # 检查是否有可打印字符
            printable = ''.join(c for c in decoded_text if c.isprintable() or c in '\n\r\t')
            if len(printable) > 10:
                printable_text = f"📝 发现可打印字符: {printable[:100]}..." if len(printable) > 100 else printable
            if not result_text:  # 如果没有发现flag或敏感信息，只返回可打印字符
                return printable_text
            else:  # 如果已经发现flag或敏感信息，附加可打印字符信息
                result_text += "\n📝 可打印字符预览:\n" + printable_text + "\n"

                return result_text if result_text else "未发现明显的LSB隐写信息"

        except Exception as e:
            return f"❌ LSB分析出错: {str(e)}"

    def analyze_png_special_sequences(self, image_path):
        """分析PNG中的特殊字节序列和可打印字符"""
        try:
            target_sequence = b'\xAE\x42\x60\x82'
            secret_sequence = b'\x9E\x97\xBA\x2A'

            with open(image_path, 'rb') as file:
                data = file.read()

            matches = list(re.finditer(re.escape(target_sequence), data))  # 获取所有匹配项
            results = []
            found_oursecret = False
            found_lsb = False

            # LSB隐写分析
            lsb_result = self.analyze_lsb_steg(image_path)
            lsb_text = ""
            if lsb_result:
                lsb_text = "\n🔍 LSB隐写分析结果:\n" + "=" * 40 + "\n" + lsb_result
                if "flag" in lsb_result.lower() or "ctf" in lsb_result.lower():
                    found_lsb = True

            # 文件签名检测字典
            FILE_SIGNATURES = {
                b'PK\x03\x04': ("ZIP压缩文件", "🔍"),
                b'\x89PNG': ("PNG图像", "🔍"),
                b'Rar!\x1A\x07\x00': ("RAR压缩文件", "🔍"),
                b'%PDF': ("PDF文档", "🔍"),
                b'\xFF\xD8\xFF': ("JPEG图像", "🔍"),
                b'\x37\x7A\xBC\xAF\x27\x1C': ("7z文件", "🔍"),
                b'\x47\x49\x46\x38': ("GIF图像", "🔍"),
                b'\x49\x44\x33': ("MP3音频", "🔍"),
                b'\x52\x49\x46\x46': ("WAV/AVI文件", "🔍"),
                b'\x25\x21\x50\x53': ("PostScript文件", "🔍"),
                b'\x7F\x45\x4C\x46': ("ELF可执行函数", "🔍"),
                b'\x4D\x5A': ("Windows EXE/DLL", "🔍"),
                b'\x1F\x8B\x08': ("GZIP压缩文件", "🔍"),
                b'\x42\x4D': ("BMP图像", "🔍"),
                b'\x50\x4B\x05\x06': ("ZIP文件尾", "📌"),
                b'\x50\x4B\x07\x08': ("ZIP跨区文件", "📌"),
                b'\x46\x4C\x56\x01': ("FLV视频", "🔍"),
                b'\x30\x26\xB2\x75\x8E\x66\xCF\x11': ("WMV/ASF视频", "🔍"),
                b'\x00\x00\x01\xBA': ("MPEG视频", "🔍"),
                b'\x00\x00\x01\xB3': ("MPEG视频序列头", "📌"),
                b'\x66\x74\x79\x70': ("MP4视频", "🔍"),
                b'\x4F\x67\x67\x53': ("OGG媒体", "🔍"),
                b'\x1A\x45\xDF\xA3': ("WebM/Matroska", "🔍"),
                b'\x30\x82': ("PKCS#7签名", "📌"),
                b'\xEF\xBB\xBF': ("UTF-8 BOM", "📌"),
                b'\xFF\xFE': ("UTF-16 LE BOM", "📌"),
                b'\xFE\xFF': ("UTF-16 BE BOM", "📌")
            }

            # 逐个分析每个AE 42 60 82序列
            for idx, match in enumerate(matches, 1):
                start = match.start()
                end = start + len(target_sequence)

                results.append(f"\n🔍 分析第 {idx} 个AE 42 60 82序列 (位置: 0x{start:X})")
                results.append("=" * 40)

                # 检查是否有secret_sequence
                if data[end:end + len(secret_sequence)] == secret_sequence:
                    results.append("📝 检测到oursecret隐写")
                    found_oursecret = True
                else:
                    # 检查后续50字节
                    subsequent_data = data[end:end + 50]

                    # 十六进制和ASCII显示
                    hex_ascii = ""
                    for i in range(0, len(subsequent_data), 16):
                        chunk = subsequent_data[i:i + 16]
                        hex_line = ' '.join(f'{b:02X}' for b in chunk)
                        ascii_line = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in chunk)
                        hex_ascii += f"{i:04x}: {hex_line.ljust(47)}  {ascii_line}\n"

                    results.append("十六进制转储:\n" + hex_ascii)

                    # 检查文件签名
                    found_signatures = []
                    for sig, (desc, icon) in FILE_SIGNATURES.items():
                        if subsequent_data.startswith(sig):
                            found_signatures.append(f"{icon} 检测到 {desc} (签名: {sig[:4].hex(' ').upper()}...)")

                    if found_signatures:
                        results.append("📌 发现文件签名:")
                        results.extend(f"  • {sig}" for sig in found_signatures)
                    else:
                        results.append("未检测到已知文件签名")

            # 检查PNG文件尾部数据
            png_end = data.rfind(b'IEND') - 4
            if png_end > 0:
                trailing_data = data[png_end + 12:]
                if trailing_data:
                    results.append("\n🔍 检查PNG尾部数据 (IEND之后):")
                    results.append("=" * 40)

                    # 检查文件签名
                    found_signatures = []
                    for sig, (desc, icon) in FILE_SIGNATURES.items():
                        if trailing_data.startswith(sig):
                            found_signatures.append(f"{icon} 检测到 {desc} (签名: {sig[:4].hex(' ').upper()}...)")

                    if found_signatures:
                        results.append("📌 发现文件签名:")
                        results.extend(f"  • {sig}" for sig in found_signatures)
                    else:
                        # 显示尾部数据的十六进制转储
                        hex_ascii = ""
                        ascii_chars = []
                        for i in range(0, min(100, len(trailing_data)), 16):
                            chunk = trailing_data[i:i + 16]
                            hex_line = ' '.join(f'{b:02X}' for b in chunk)
                            ascii_line = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in chunk)
                            hex_ascii += f"{i:04x}: {hex_line.ljust(47)}  {ascii_line}\n"
                            ascii_chars.extend([chr(b) for b in chunk if 32 <= b <= 126])

                        results.append("十六进制转储:\n" + hex_ascii)

                        # 提取并连接可打印ASCII字符
                        ascii_string = ''.join(ascii_chars)
                        if ascii_string:
                            results.append("\n📝提取的可打印字符串:")
                            results.append(f"  {ascii_string}")
            # 检查可打印文本
            printable_text = ""
            try:
                tail_data = data[-200:] if len(data) > 200 else data
                printable = ''.join(c for c in tail_data.decode('latin1', errors='replace'))
                if len(printable) > 10:
                    printable_text = "\n🔍 可打印字符分析:\n" + "=" * 40 + "\n"
                    printable_text += printable[:500] + ("..." if len(printable) > 500 else "")
            except:
                pass

            # 创建结果显示对话框
            if results or printable_text or lsb_text:
                dialog = QDialog(self)
                dialog.setWindowTitle("PNG综合分析结果")
                dialog.setMinimumSize(700, 600)
                dialog.setStyleSheet("""
                    QDialog {
                        background-color: rgb(35, 35, 35);
                    }
                    QTextEdit {
                        background-color: rgb(45, 45, 45);
                        color: white;
                        font-family: Consolas;
                        font-size: 10pt;
                        border: none;
                        padding: 10px;
                    }
                    QLabel {
                        color: white;
                    }
                """)

                layout = QVBoxLayout(dialog)

                text_edit = QTextEdit()
                text_edit.setReadOnly(True)
                text_edit.setStyleSheet("color: white;")

                full_result = ""
                if lsb_text:
                    full_result += lsb_text + "\n" + "=" * 40 + "\n"
                if results:
                    full_result += "\n".join(results) + "\n" + "=" * 40 + "\n"
                if printable_text:
                    full_result += printable_text

                text_edit.setPlainText(full_result)

                copy_button = PushButton("复制结果")
                copy_button.clicked.connect(lambda: QGuiApplication.clipboard().setText(full_result))

                layout.addWidget(text_edit)
                layout.addWidget(copy_button)

                dialog.exec()

                return full_result

            return "未检测到特殊字节序列或可打印字符"
        except Exception as e:
            return f"❌ PNG分析出错: {str(e)}"
    def analyze_jpg_trailing_data(self, image_path):
        """分析JPG文件结尾标记后的数据，并在对话框中显示结果"""
        try:
            with open(image_path, 'rb') as file:
                data = file.read()

            # 查找所有FF D9标记位置
            eoi_markers = [match.start() for match in re.finditer(b'\xFF\xD9', data)]

            if not eoi_markers:
                QMessageBox.information(self, "分析结果", "未找到有效的JPG结束标记(FF D9)")
                return "未找到有效的JPG结束标记(FF D9)"

            # 创建结果显示对话框
            dialog = QDialog(self)
            dialog.setWindowTitle("JPG文件尾部数据分析")
            dialog.setMinimumSize(900, 700)
            dialog.setStyleSheet("""
                QDialog {
                    background-color: rgb(35, 35, 35);
                }
                QTextEdit {
                    background-color: rgb(45, 45, 45);
                    color: white;
                    font-family: Consolas;
                    font-size: 10pt;
                    border: none;
                    padding: 10px;
                }
                QLabel {
                    color: white;
                    font-size: 12pt;
                    font-weight: bold;
                }
                QPushButton {
                    min-width: 100px;
                    min-height: 30px;
                    background-color: rgb(70, 70, 70);
                    color: white;
                    border-radius: 5px;
                }
                QPushButton:hover {
                    background-color: rgb(90, 90, 90);
                }
            """)

            layout = QVBoxLayout(dialog)

            # title_label = QLabel(f"JPG文件分析: {os.path.basename(image_path)}")
            # layout.addWidget(title_label)

            text_edit = QTextEdit()
            text_edit.setReadOnly(True)
            text_edit.setStyleSheet("color: white;")

            # 完整的文件签名检测字典
            FILE_SIGNATURES = {
                b'PK\x03\x04': ("ZIP压缩文件", "🔍"),
                b'\x89PNG': ("PNG图像", "🔍"),
                b'Rar!\x1A\x07\x00': ("RAR压缩文件", "🔍"),
                b'%PDF': ("PDF文档", "🔍"),
                b'\xFF\xD8\xFF': ("JPEG图像", "🔍"),
                b'\x37\x7A\xBC\xAF\x27\x1C': ("7z文件", "🔍"),
                b'\x47\x49\x46\x38': ("GIF图像", "🔍"),
                b'\x49\x44\x33': ("MP3音频", "🔍"),
                b'\x52\x49\x46\x46': ("WAV/AVI文件", "🔍"),
                b'\x25\x21\x50\x53': ("PostScript文件", "🔍"),
                b'\x7F\x45\x4C\x46': ("ELF可执行文件", "🔍"),
                b'\x4D\x5A': ("Windows EXE/DLL", "🔍"),
                b'\x1F\x8B\x08': ("GZIP压缩文件", "🔍"),
                b'\x42\x4D': ("BMP图像", "🔍"),
                b'\x50\x4B\x05\x06': ("ZIP文件尾", "📌"),
                b'\x50\x4B\x07\x08': ("ZIP跨区文件", "📌"),
                b'\x46\x4C\x56\x01': ("FLV视频", "🔍"),
                b'\x30\x26\xB2\x75\x8E\x66\xCF\x11': ("WMV/ASF视频", "🔍"),
                b'\x00\x00\x01\xBA': ("MPEG视频", "🔍"),
                b'\x00\x00\x01\xB3': ("MPEG视频序列头", "📌"),
                b'\x66\x74\x79\x70': ("MP4视频", "🔍"),
                b'\x4F\x67\x67\x53': ("OGG媒体", "🔍"),
                b'\x1A\x45\xDF\xA3': ("WebM/Matroska", "🔍"),
                b'\x30\x82': ("PKCS#7签名", "📌"),
                b'\xEF\xBB\xBF': ("UTF-8 BOM", "📌"),
                b'\xFF\xFE': ("UTF-16 LE BOM", "📌"),
                b'\xFE\xFF': ("UTF-16 BE BOM", "📌")
            }

            result = f"📁 文件: {os.path.basename(image_path)}\n"
            result += f"📏 文件大小: {len(data)} 字节 (0x{len(data):X})\n"
            result += f"🔎 发现 {len(eoi_markers)} 个FF D9标记\n\n"
            result += "=" * 60 + "\n"

            meaningful_data_found = False

            for i, pos in enumerate(eoi_markers):
                # 确定数据范围
                if i == len(eoi_markers) - 1:
                    trailing_data = data[pos + 2:]
                else:
                    trailing_data = data[pos + 2:eoi_markers[i + 1]]

                if not trailing_data:
                    continue  # 跳过空数据

                meaningful_data_found = True

                result += f"\n🛑 标记 #{i + 1}\n"
                result += f"📍 位置: 字节 {pos} (0x{pos:X})\n"
                result += f"📊 数据长度: {len(trailing_data)} 字节\n\n"

                # 检查文件签名
                found_signatures = []
                for sig, (desc, icon) in FILE_SIGNATURES.items():
                    if trailing_data.startswith(sig):
                        found_signatures.append(f"{icon} {desc} (签名: {sig[:4].hex(' ').upper()}...)")

                if found_signatures:
                    result += "📌 发现文件签名:\n"
                    result += "\n".join(f"  • {sig}" for sig in found_signatures) + "\n\n"

                # 检查可打印文本
                try:
                    decoded = trailing_data.decode('utf-8', errors='replace')
                    printable = ''.join(c for c in decoded if c.isprintable() or c in '\n\r\t')
                    if len(printable) > 10:
                        result += "📝 可打印文本:\n"
                        result += "----------------------------------------\n"
                        result += textwrap.indent(printable[:500], "  ")
                        if len(printable) > 500:
                            result += "\n... (截断，完整内容请查看原始数据)"
                        result += "\n\n"
                except UnicodeDecodeError:
                    try:
                        decoded = trailing_data.decode('gbk', errors='replace')
                        printable = ''.join(c for c in decoded if c.isprintable() or c in '\n\r\t')
                        if len(printable) > 10:
                            result += "📝 可打印文本(GBK编码):\n"
                            result += "----------------------------------------\n"
                            result += textwrap.indent(printable[:500], "  ")
                            if len(printable) > 500:
                                result += "\n... (截断，完整内容请查看原始数据)"
                            result += "\n\n"
                    except:
                        pass

                # 十六进制和ASCII转储
                result += "🔢 十六进制转储 (前128字节):\n"
                result += "偏移量   00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F   ASCII\n"
                result += "-------- " + "-" * 48 + "  " + "-" * 16 + "\n"

                dump_size = min(128, len(trailing_data))
                for j in range(0, dump_size, 16):
                    chunk = trailing_data[j:j + 16]
                    hex_part = ' '.join(f"{b:02X}" for b in chunk)
                    ascii_part = ''.join(chr(b) if 32 <= b <= 126 else '.' for b in chunk)
                    result += f"{j:08X}  {hex_part.ljust(47)}  {ascii_part}\n"

                result += "\n" + "=" * 60 + "\n"

            if not meaningful_data_found:
                result += "\n⚠️ 所有FF D9标记后均未发现有意义的数据\n"

            text_edit.setPlainText(result)

            # 添加按钮布局
            button_layout = QHBoxLayout()

            copy_button = PushButton("复制结果")
            copy_button.clicked.connect(lambda: QGuiApplication.clipboard().setText(result))

            save_button = PushButton("保存结果")

            def save_result():
                file_path, _ = QFileDialog.getSaveFileName(dialog, "保存分析结果", "", "Text Files (*.txt);;All Files (*)")
                if file_path:
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(result)
                    QMessageBox.information(dialog, "保存成功", f"分析结果已保存到:\n{file_path}")

            save_button.clicked.connect(save_result)

            close_button = PushButton("关闭")
            close_button.clicked.connect(dialog.close)

            button_layout.addWidget(copy_button)
            button_layout.addWidget(save_button)
            button_layout.addWidget(close_button)

            layout.addWidget(text_edit)
            layout.addLayout(button_layout)

            dialog.exec()

            return result

        except Exception as e:
            QMessageBox.critical(self, "错误", f"分析出错: {str(e)}")
            return f"JPG分析出错: {str(e)}"
    def _display_image(self, pixmap, file_path):
        """显示图像并更新状态"""
        self.current_image = pixmap.toImage()
        self.image_label.setPixmap(pixmap)
        self.image_label.adjustSize()

        # 获取格式信息
        format_info = "未知格式"
        try:
            reader = QImageReader(file_path)
            format_info = reader.format()
        except:
            pass

        info = f"尺寸: {pixmap.width()}x{pixmap.height()} 格式: {format_info}"
        self.status_label.setText(info)
        self.status_label.setStyleSheet("color: cyan;")

    def preview_text(self, file_path):
        try:
            ext = os.path.splitext(file_path)[1].lower()

            if ext == '.docx':
                # 处理 .docx 文件
                try:
                    from docx import Document
                    doc = Document(file_path)
                    text = "\n".join([para.text for para in doc.paragraphs])
                    self.text_edit.setText(text)
                    self.status_label.setText(f"编码: Word文档 (DOCX) | 大小: {os.path.getsize(file_path)} 字节")
                except ImportError:
                    self.show_error("请安装 python-docx 库以支持 .docx 文件预览")
                except Exception as e:
                    self.show_error(f"读取 .docx 文件失败: {str(e)}")

            elif ext == '.doc':
                # 处理 .doc 文件（需要 pywin32，仅限 Windows）
                try:
                    import win32com.client
                    word = win32com.client.Dispatch("Word.Application")
                    doc = word.Documents.Open(os.path.abspath(file_path))
                    text = doc.Content.Text
                    word.Quit()
                    self.text_edit.setText(text)
                    self.status_label.setText(f"编码: Word文档 (DOC) | 大小: {os.path.getsize(file_path)} 字节")
                except ImportError:
                    self.show_error("请安装 pywin32 库以支持 .doc 文件预览（仅限 Windows）")
                except Exception as e:
                    self.show_error(f"读取 .doc 文件失败: {str(e)}")

            else:
                # 处理普通文本文件（如 .txt, .csv, .xml 等）
                try:
                    with open(file_path, 'rb') as f:
                        raw_data = f.read(4096)  # 读取前 4096 字节

                    # 尝试 UTF-8 解码
                    try:
                        text = raw_data.decode('utf-8')
                        self.text_edit.setText(text)
                        self.status_label.setText(f"编码: utf-8 | 大小: {os.path.getsize(file_path)} 字节")
                        return
                    except UnicodeDecodeError:
                        pass

                    # 尝试 GBK 解码（中文常见编码）
                    try:
                        text = raw_data.decode('gbk')
                        self.text_edit.setText(text)
                        self.status_label.setText(f"编码: gbk | 大小: {os.path.getsize(file_path)} 字节")
                        return
                    except UnicodeDecodeError:
                        pass

                    # 如果无法解码为文本，显示十六进制预览
                    hex_data = ' '.join(f'{b:02x}' for b in raw_data[:1000])  # 显示前 1000 字节的十六进制
                    self.text_edit.setText(f"无法解码为文本，Hex 预览:\n{hex_data}...")
                    self.status_label.setText(f"编码: 二进制 | 大小: {os.path.getsize(file_path)} 字节")

                except Exception as e:
                    self.show_error(f"读取文件失败: {str(e)}")

        except Exception as e:
            self.show_error(f"预览失败: {str(e)}")

    def show_error(self, message):
        self.text_edit.setText("")
        self.status_label.setText(message)

        self.status_label.setStyleSheet("color: red;")


class MultiFilePreviewWindow(QDialog):
    """多文件预览窗口（修复版）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("文件预览窗口")
        self.setMinimumSize(1000, 700)

        self.main_layout = QHBoxLayout(self)

        self.file_list = QListWidget()
        self.file_list.setFixedWidth(250)
        self.file_list.itemClicked.connect(self.on_file_selected)
        self.main_layout.addWidget(self.file_list)

        self.preview_window = FilePreviewWindow()
        self.preview_window.setMinimumWidth(750)
        self.main_layout.addWidget(self.preview_window)

        self.status_bar = QLabel()
        self.status_bar.setAlignment(Qt.AlignCenter)
        self.main_layout.addWidget(self.status_bar)

        self.setStyleSheet("""
            QDialog {
                background-color: rgb(35, 35, 35);
            }
            QListWidget {
                background-color: rgb(45, 45, 45);
                color: white;
                border: 1px solid rgb(100, 100, 100);
                font-size: 11pt;
            }
            QListWidget::item {
                padding: 8px;
                border-bottom: 1px solid rgb(70, 70, 70);
            }
            QListWidget::item:hover {
                background-color: rgb(60, 60, 60);
            }
            QListWidget::item:selected {
                background-color: rgb(255, 105, 180);
                color: white;
            }
            QLabel#status_bar {
                border-top: 1px solid gray;
                padding: 5px;
                color: white;
            }
        """)
        self.status_bar.setObjectName("status_bar")

    def set_files(self, file_paths):
        self.file_list.clear()
        for path in file_paths:
            item = QListWidgetItem(os.path.basename(path))
            item.setData(Qt.UserRole, path)
            self.file_list.addItem(item)

        if self.file_list.count() > 0:
            self.file_list.setCurrentRow(0)
            self.on_file_selected(self.file_list.currentItem())

    def on_file_selected(self, item):
        file_path = item.data(Qt.UserRole)
        try:
            self.preview_window.preview_file(file_path)
        except Exception as e:
            self.status_bar.setText(f"预览失败: {str(e)}")
            self.status_bar.setStyleSheet("color: red;")


class MainWindow(QWidget, Ui_Form):
    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.setAcceptDrops(True)
        self.ConvertToHexButton.clicked.connect(self.convert_to_hex)
        self.extension_offset_map = {
            'png': '0',
            'exe': '64',
            'xml': '0',
            'pcapng': '6',
            'svg': '0',
            'vmdk': '0',
            'png_plain': '0',
            'exe_plain': '64',
            'xml_plain': '0',
            'pcap_plain': '6',
            'svg_plain': '0',
            'jpg_plain': '0',
            'license_plain': '0'
        }
        self.compressedZipPath = ''
        self.plainZipPath = ''
        self.plainFilePath = ''
        self.filesToCompress = []
        self.command_thread = None
        self.compression_mode = None
        self.bind()

        self.PreviewButton = PushButton("预览文件")
        self.PreviewButton.setMinimumHeight(35)
        self.PreviewButton.setProperty("previewButton", "true")
        self.PreviewButton.setStyleSheet("""
            QPushButton[previewButton="true"] {
                background-color: rgb(255, 105, 180);
                color: white;
                border-radius: 5px;
                border: none;
                padding: 10px;
                font-size: 10pt;
                font-weight: bold;
            }
            QPushButton[previewButton="true"]:hover {
                background-color: rgb(255, 130, 200);
            }
            QPushButton[previewButton="true"]:pressed {
                background-color: rgb(220, 80, 150);
            }
        """)
        self.PreviewButton.clicked.connect(self.preview_selected_file)

        target_file_layout = self.findChild(QHBoxLayout)
        if target_file_layout:
            target_file_layout.insertWidget(2, self.PreviewButton)

        self.setup_drop_targets()

    def setup_drop_targets(self):
        """为具体输入框注册拖拽目标，避免嵌套布局坐标误判。"""
        self._drop_targets = {}
        targets = [
            (self.ViewCompressedZip, 'compressed_zip'),
            (self.ViewPlainFile, 'plain_file'),
            (self.CompressOutputPath, 'plain_zip'),
            (self.FilesToCompressInput, 'files_to_compress'),
        ]

        for widget, target in targets:
            self._register_drop_target(widget, target)

    def _register_drop_target(self, widget, target):
        if not widget:
            return

        widget.setAcceptDrops(True)
        widget.installEventFilter(self)
        self._drop_targets[widget] = target

        viewport = widget.viewport() if hasattr(widget, 'viewport') else None
        if viewport:
            viewport.setAcceptDrops(True)
            viewport.installEventFilter(self)
            self._drop_targets[viewport] = target

    def eventFilter(self, obj, event):
        if hasattr(self, '_drop_targets') and obj in self._drop_targets:
            event_type = event.type()
            if event_type == QtCore.QEvent.Type.DragEnter and event.mimeData().hasUrls():
                event.acceptProposedAction()
                return True

            if event_type == QtCore.QEvent.Type.Drop:
                self.handle_file_drop(event.mimeData().urls(), self._drop_targets[obj])
                event.acceptProposedAction()
                return True

        return super().eventFilter(obj, event)

    def preview_selected_file(self):
        if not self.compressedZipPath:
            QMessageBox.warning(self, "警告", "请先选择加密压缩包")
            return

        if not self.compression_mode:
            QMessageBox.warning(self, "警告", "请先查看压缩包信息以确定压缩模式")
            return

        try:
            with zipfile.ZipFile(self.compressedZipPath, 'r') as zip_ref:
                file_list = zip_ref.namelist()
                print("压缩包内文件列表:", file_list)

                if not file_list:
                    QMessageBox.warning(self, "警告", "压缩包中没有文件")
                    return

                temp_dir = tempfile.mkdtemp(prefix="bkcrack_preview_")
                print("临时目录路径:", temp_dir)

                temp_files = []
                key = self.InputKey.toPlainText().strip()

                if self.compression_mode == 'store':
                    for file in file_list:
                        try:
                            temp_path = os.path.join(temp_dir, os.path.basename(file))
                            print("正在处理文件:", file, "=>", temp_path)

                            if key:
                                key_parts = key.split()
                                if len(key_parts) == 3:
                                    command = ["bkcrack.exe", "-C", self.compressedZipPath,
                                               "-c", file, "-k", *key_parts, "-d", temp_path]
                                    result = subprocess.run(command, capture_output=True, text=True)
                                    print("解密命令输出:", result.stdout)
                                    if result.returncode != 0:
                                        print("解密失败:", result.stderr)
                                        continue

                            else:
                                with zipfile.ZipFile(self.compressedZipPath, 'r') as zip_ref:
                                    zip_ref.extract(file, temp_dir)

                            if os.path.exists(temp_path):
                                temp_files.append(temp_path)
                                print("文件提取成功:", temp_path)
                            else:
                                print("文件提取失败:", temp_path)
                        except Exception as e:
                            print(f"处理文件 {file} 时出错: {str(e)}")
                            continue

                elif self.compression_mode == 'deflate':
                    output_zip = os.path.join(temp_dir, "1.zip")
                    password = "1"

                    self.append_colored_output(f"\n检测到压缩模式为: {self.compression_mode}", QColor("cyan"))
                    self.append_colored_output("将自动使用 -U 命令创建新压缩包 (密码:1) ", QColor("cyan"))
                    self.append_colored_output(f"输出路径: {output_zip}", QColor("cyan"))

                    key_parts = key.split()
                    if len(key_parts) == 3:
                        command = ["bkcrack.exe", "-C", self.compressedZipPath,
                                   "-c", file_list[0], "-k", *key_parts, "-U", output_zip, password]
                        result = subprocess.run(command, capture_output=True, text=True)
                        print("U命令输出:", result.stdout)

                        if os.path.exists(output_zip):
                            seven_zip_path = self.find_7zip()
                            if seven_zip_path:
                                extract_dir = temp_dir
                                seven_zip_command = [
                                    seven_zip_path,
                                    "x",
                                    f"-p{password}",
                                    output_zip,
                                    f"-o{extract_dir}",
                                    "-y"
                                ]

                                try:
                                    result = subprocess.run(
                                        seven_zip_command,
                                        capture_output=True,
                                        text=True
                                    )

                                    if result.returncode == 0:
                                        for root, _, files in os.walk(extract_dir):
                                            for file in files:
                                                if file != "1.zip":
                                                    temp_files.append(os.path.join(root, file))
                                        print("7-Zip解压成功")
                                    else:
                                        print("7-Zip解压失败:", result.stderr)
                                        try:
                                            with zipfile.ZipFile(output_zip, 'r') as zip_ref:
                                                zip_ref.extractall(extract_dir, pwd=password.encode('utf-8'))
                                            for root, _, files in os.walk(extract_dir):
                                                for file in files:
                                                    if file != "1.zip":
                                                        temp_files.append(os.path.join(root, file))
                                            print("使用zipfile模块解压成功")
                                        except Exception as e:
                                            print("zipfile解压失败:", str(e))
                                except Exception as e:
                                    print("7-Zip执行出错:", str(e))
                            else:
                                print("未找到7-Zip，尝试使用Python的zipfile模块")
                                try:
                                    with zipfile.ZipFile(output_zip, 'r') as zip_ref:
                                        zip_ref.extractall(temp_dir, pwd=password.encode('utf-8'))
                                    for root, _, files in os.walk(temp_dir):
                                        for file in files:
                                            if file != "1.zip":
                                                temp_files.append(os.path.join(root, file))
                                    print("使用zipfile模块解压成功")
                                except Exception as e:
                                    print("zipfile解压失败:", str(e))
                        else:
                            print("U命令执行失败，未生成输出文件")

                # 过滤出支持预览的文件
                supported_extensions = ('.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp',
                                        '.txt', '.csv', '.xml', '.json', '.html', '.htm', '.docx', '.doc')
                previewable_files = [f for f in temp_files
                                     if os.path.splitext(f)[1].lower() in supported_extensions]

                if not previewable_files:
                    raise Exception("该文件不支持预览")
                print("最终可预览文件列表:", previewable_files)
                preview = MultiFilePreviewWindow(self)
                preview.set_files(previewable_files)
                preview.exec()

        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法预览文件: {str(e)}")
        finally:
            QtCore.QTimer.singleShot(0, lambda: self.cleanup_temp_files(temp_dir))

    def find_7zip(self):
        """查找7-Zip可执行文件路径"""
        possible_paths = [
            "C:\\Program Files\\7-Zip\\7z.exe",
            "C:\\Program Files (x86)\\7-Zip\\7z.exe",
            "D:\\压缩\\7-Zip\\7z.exe",
            os.path.join(os.environ.get("ProgramFiles", ""), "7-Zip", "7z.exe"),
            os.path.join(os.environ.get("ProgramFiles(x86)", ""), "7-Zip", "7z.exe"),
            os.path.join(os.environ.get("压缩", ""), "7-Zip", "7z.exe"),
        ]

        for path in possible_paths:
            if os.path.exists(path):
                return path

        try:
            result = subprocess.run(["where", "7z"], capture_output=True, text=True)
            if result.returncode == 0:
                return result.stdout.strip()
        except:
            pass

        return None

    def cleanup_temp_files(self, temp_dir):
        try:
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception as e:
            print(f"清理临时文件时出错: {str(e)}")

    def _paths_from_drop_urls(self, urls):
        return [url.toLocalFile() for url in urls if url.isLocalFile() and url.toLocalFile()]

    def _drop_target_at(self, pos):
        child = self.childAt(pos)
        while child:
            if hasattr(self, '_drop_targets') and child in self._drop_targets:
                return self._drop_targets[child]
            child = child.parentWidget()
        return None

    def handle_file_drop(self, urls, target=None):
        paths = self._paths_from_drop_urls(urls)
        if not paths:
            return

        file_path = paths[0]
        is_zip = file_path.lower().endswith('.zip')

        if target == 'compressed_zip':
            if not is_zip:
                QMessageBox.warning(self, "拖拽失败", "加密压缩包区域只接受 ZIP 文件")
                return
            self.UpdateCompressedFilePath(file_path)
            self.append_colored_output(f"已拖拽选择加密压缩包(-C): {file_path}", QColor("yellow"))
            self.get_zip_contents(file_path, is_encrypted=True)
            return

        if target == 'plain_zip':
            if not is_zip:
                QMessageBox.warning(self, "拖拽失败", "明文压缩包区域只接受 ZIP 文件")
                return
            self.plainZipPath = file_path
            self.CompressOutputPath.setPlainText(file_path)
            self.append_colored_output(f"已拖拽选择明文压缩包(-P): {file_path}", QColor("yellow"))
            self.get_zip_contents(file_path, is_encrypted=False)
            return

        if target == 'files_to_compress':
            self.filesToCompress = paths
            self.FilesToCompressInput.setPlainText("\n".join(paths))
            self.append_colored_output(f"已拖拽选择 {len(paths)} 个文件用于创建明文压缩包(-P)", QColor("yellow"))
            return

        if target == 'plain_file' or not is_zip:
            self.UpdatePlainFilePath(file_path)
            self.append_colored_output(f"已拖拽选择明文文件(-p): {file_path}", QColor("yellow"))
            self.auto_fill_offset_from_path(file_path)
            self.PlainTextContent.setPlainText(os.path.basename(file_path))
            return

        self.UpdateCompressedFilePath(file_path)
        self.append_colored_output(f"已拖拽选择加密压缩包(-C): {file_path}", QColor("yellow"))
        self.get_zip_contents(file_path, is_encrypted=True)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        self.handle_file_drop(event.mimeData().urls(), self._drop_target_at(event.position().toPoint()))
        event.acceptProposedAction()

    def clear_all(self):
        """清除所有输入和输出"""
        self.compressedZipPath = ''
        self.plainZipPath = ''
        self.plainFilePath = ''
        self.filesToCompress = []
        self.compression_mode = None

        self.ViewCompressedZip.clear()
        self.ViewPlainFile.clear()
        self.TargetFileCombo.clear()
        self.OffsetInput.clear()
        self.PlainTextContent.clear()
        self.InputKey.clear()
        self.OutputZipEdit.clear()
        self.NewPasswordEdit.clear()
        self.HexOffsetInput.clear()
        self.HexPatternInput.clear()
        self.DirectHexOffsetInput.clear()
        self.DirectHexPatternInput.clear()
        self.FilesToCompressInput.clear()
        self.CompressPasswordInput.clear()
        self.CompressOutputPath.clear()
        self.PasswordLengthInput.clear()
        self.ByteBruteLengthInput.clear()  # Add this line
        self.OutPutArea.clear()

        if self.command_thread and self.command_thread.isRunning():
            self.command_thread.stop()
            self.command_thread.quit()
            self.command_thread.wait()

        self.append_colored_output("已清除所有输入和输出", QColor("cyan"))

    def stop_attack(self):
        """停止当前正在进行的攻击"""
        if self.command_thread and self.command_thread.isRunning():
            self.command_thread.stop()  # 先优雅停止
            self.command_thread.quit()  # 发送退出信号

            # 等待线程结束，但不超过5秒
            if not self.command_thread.wait(5000):  # 5000毫秒=5秒
                self.command_thread.terminate()  # 如果超时则强制终止
                self.command_thread.wait()  # 再次等待

            self.append_colored_output("已停止当前攻击", QColor("red"))
        else:
            self.append_colored_output("没有正在运行的攻击", QColor("yellow"))

    # Add this method to the MainWindow class
    def byte_brute_force(self):
        """Perform byte-based brute force attack on the ZIP file"""
        if not self.compressedZipPath:
            self.append_colored_output("请先选择加密压缩包", QColor("red"))
            return

        try:
            length = int(self.ByteBruteLengthInput.toPlainText().strip())
            if length < 1 or length > 4:  # Limit to reasonable length
                self.append_colored_output("密码长度应在1-4之间", QColor("red"))
                return
        except ValueError:
            self.append_colored_output("请输入有效的密码长度", QColor("red"))
            return

        # Create a temporary directory for extraction
        temp_dir = tempfile.mkdtemp(prefix="byte_brute_")
        self.append_colored_output(f"创建临时目录: {temp_dir}", QColor("yellow"))

        # Run the brute force in a separate thread
        def run_brute_force():
            found = False
            password = b""

            try:
                with zipfile.ZipFile(self.compressedZipPath, 'r') as fz:
                    # Generate all possible byte combinations of given length
                    total = 256 ** length
                    self.append_colored_output(f"开始爆破 {length} 字节密码 (共 {total} 种可能)...", QColor("yellow"))

                    # Create progress bar
                    progress = 0
                    self.append_colored_output(f"进度: 0/{total}", QColor("yellow"))

                    # Use itertools to generate all possible combinations
                    import itertools
                    for attempt in itertools.product(range(256), repeat=length):
                        current_password = bytes(attempt)
                        try:
                            # Try to extract the first file
                            first_file = fz.namelist()[0]
                            with fz.open(first_file, pwd=current_password) as f:
                                # Just read a small part to verify
                                f.read(16)

                            password = current_password
                            found = True
                            break
                        except:
                            continue

                        # Update progress every 1000 attempts
                        progress += 1
                        if progress % 1000 == 0:
                            self.append_colored_output(f"进度: {progress}/{total}", QColor("yellow"))

                    if found:
                        # 改进密码显示格式
                        hex_repr = password.hex()
                        display_password = ' '.join(f'{b:02X}' for b in password)

                        self.append_colored_output(f"\n✅ 成功破解密码", QColor("lightgreen"))
                        self.append_colored_output(f"原始字节: {password}", QColor("lightgreen"))
                        self.append_colored_output(f"十六进制表示: {display_password}", QColor("lightgreen"))

                        if all(32 <= b <= 126 for b in password):  # 如果是可打印ASCII字符
                            try:
                                text_repr = password.decode('utf-8')
                                self.append_colored_output(f"文本表示: {text_repr}", QColor("lightgreen"))
                            except:
                                pass

                        # Extract all files
                        output_dir = os.path.join(os.path.dirname(self.compressedZipPath),
                                                  f"extracted_{os.path.basename(self.compressedZipPath)}")
                        os.makedirs(output_dir, exist_ok=True)

                        with zipfile.ZipFile(self.compressedZipPath, 'r') as fz:
                            fz.extractall(path=output_dir, pwd=password)

                        self.append_colored_output(f"\n文件已解压到: {output_dir}", QColor("lightgreen"))
                        self.append_colored_output("解压出的文件内容:", QColor("lightgreen"))

                        for file in fz.namelist():
                            file_path = os.path.join(output_dir, file)
                            self.append_colored_output(f"\n文件: {file}", QColor("cyan"))
                            try:
                                with open(file_path, 'r', encoding='utf-8') as f:
                                    content = f.read(200)  # Read first 200 chars
                                    self.append_colored_output(f"\n内容预览:\n{content}", QColor("pink"))
                            except UnicodeDecodeError:
                                # Binary file
                                with open(file_path, 'rb') as f:
                                    content = f.read(100)  # Read first 100 bytes
                                    self.append_colored_output("二进制文件，十六进制预览:", QColor("pink"))
                                    self.append_colored_output(content.hex(), QColor("pink"))
                    else:
                        self.append_colored_output("\n❌ 未能破解密码", QColor("red"))
            except Exception as e:
                self.append_colored_output(f"爆破过程中出错: {str(e)}", QColor("red"))
            finally:
                # Clean up temp dir
                try:
                    shutil.rmtree(temp_dir)
                except:
                    pass

        # Start the brute force in a new thread
        thread = threading.Thread(target=run_brute_force)
        thread.start()

    def recover_password(self):
        """Recover password using bkcrack's -r option"""
        key = self.InputKey.toPlainText()
        if not key:
            self.append_colored_output("请先输入密钥", QColor("red"))
            return

        key_parts = key.strip().split()
        if len(key_parts) != 3:
            self.append_colored_output("密钥格式不正确，应为3个部分", QColor("red"))
            return

        length_range = self.PasswordLengthInput.toPlainText().strip()
        if not length_range:
            self.append_colored_output("请输入密码长度范围 (如: 10 或 8..12)", QColor("red"))
            return

        command = ["bkcrack.exe", "-k", *key_parts, "-r", length_range, "?p"]

        self.append_colored_output("\n正在尝试恢复密码...", QColor("yellow"))
        self.append_colored_output("执行命令: " + " ".join(command), QColor("yellow"))

        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                shell=True
            )

            output_lines = []
            password = ""
            hex_repr = ""

            while True:
                line = process.stdout.readline()
                if not line:
                    break
                output_lines.append(line.strip())
                self.append_colored_output(line.strip(), QColor("yellow"))

                if "as text:" in line:
                    password = line.split(":", 1)[1].strip().strip('"\'')
                elif "as bytes:" in line:
                    hex_repr = line.split(":", 1)[1].strip()
                elif "Password:" in line and not password:
                    password = line.split(":", 1)[1].strip()

            process.wait()

            if password:
                if hex_repr:
                    try:
                        hex_chars = hex_repr.split()
                        password_bytes = bytes.fromhex("".join(hex_chars))
                        password = password_bytes.decode('utf-8', errors='replace')
                    except:
                        pass

                self.append_colored_output(f"\n✅ 密码恢复成功!", QColor("lightgreen"))

                display_password = password.replace(" ", "[空格]")
                self.append_colored_output(f"恢复的密码: {display_password}", QColor("lightgreen"))

                if hex_repr:
                    self.append_colored_output(f"十六进制表示: {hex_repr}", QColor("lightgreen"))

                self.analyze_password(password)
            else:
                self.append_colored_output("\n❌ 无法通过常规方法恢复密码，尝试字节爆破...", QColor("red"))
                self.brute_force_bytes(key_parts)

        except Exception as e:
            self.append_colored_output(f"密码恢复过程中出错: {str(e)}", QColor("red"))

    def brute_force_bytes(self, key_parts):
        """Brute force password bytes when normal recovery fails"""
        try:
            # 获取用户输入的密码长度范围
            length_range = self.PasswordLengthInput.toPlainText().strip()
            if not length_range:
                length_range = "1..20"  # 默认值
                self.append_colored_output(f"使用默认长度范围: {length_range}", QColor("yellow"))

            command = ["bkcrack.exe", "-k", *key_parts, "-r", length_range, "?b"]

            self.append_colored_output("\n正在尝试字节爆破...", QColor("yellow"))
            self.append_colored_output("执行命令: " + " ".join(command), QColor("yellow"))

            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                shell=True
            )

            output_lines = []
            hex_repr = ""

            while True:
                line = process.stdout.readline()
                if not line:
                    break
                output_lines.append(line.strip())
                self.append_colored_output(line.strip(), QColor("yellow"))

                if "as bytes:" in line:
                    hex_repr = line.split(":", 1)[1].strip()

            process.wait()

            if hex_repr:
                self.append_colored_output("\n✅ 字节爆破成功!", QColor("lightgreen"))
                self.append_colored_output(f"十六进制表示: {hex_repr}", QColor("lightgreen"))

                try:
                    # Convert hex to bytes
                    hex_chars = hex_repr.split()
                    password_bytes = bytes.fromhex("".join(hex_chars))

                    # Try to decode as text
                    try:
                        password = password_bytes.decode('utf-8', errors='replace')
                        self.append_colored_output(f"文本表示: {password}", QColor("lightgreen"))
                    except:
                        password = "无法解码为UTF-8文本"
                        self.append_colored_output("无法解码为UTF-8文本", QColor("yellow"))

                    # Calculate MD5 hashes
                    import hashlib
                    md5_hash = hashlib.md5(password_bytes).hexdigest()
                    self.append_colored_output(f"MD5 (小写): {md5_hash}", QColor("cyan"))
                    self.append_colored_output(f"MD5 (大写): {md5_hash.upper()}", QColor("cyan"))

                    # Calculate SHA-1 for good measure
                    sha1_hash = hashlib.sha1(password_bytes).hexdigest()
                    self.append_colored_output(f"SHA-1 (小写): {sha1_hash}", QColor("cyan"))
                    self.append_colored_output(f"SHA-1 (大写): {sha1_hash.upper()}", QColor("cyan"))

                except Exception as e:
                    self.append_colored_output(f"处理字节数据时出错: {str(e)}", QColor("red"))
            else:
                self.append_colored_output("\n❌ 字节爆破失败", QColor("red"))

        except Exception as e:
            self.append_colored_output(f"字节爆破过程中出错: {str(e)}", QColor("red"))

    def analyze_password(self, password):
        """Analyze the recovered password and show special characters"""
        self.append_colored_output("\n密码分析:", QColor("cyan"))

        display_password = password.replace(" ", "[空格]")
        self.append_colored_output(f"显示密码: {display_password}", QColor("cyan"))

        special_chars = " !\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
        analyzed = []
        for char in password:
            if char == " ":
                analyzed.append('[空格]')
            elif char in special_chars:
                analyzed.append(f'[{char}]')
            else:
                analyzed.append(char)

        self.append_colored_output(f"字符分析: {''.join(analyzed)}", QColor("cyan"))

        hex_repr = binascii.hexlify(password.encode('utf-8')).decode('utf-8')
        formatted_hex = ' '.join([hex_repr[i:i + 2] for i in range(0, len(hex_repr), 2)])
        self.append_colored_output(f"完整十六进制: {formatted_hex}", QColor("cyan"))

        self.append_colored_output(f"实际长度: {len(password)} 字符", QColor("cyan"))
        self.append_colored_output(f"显示长度: {len(display_password.replace('[空格]', ' '))} 字符", QColor("cyan"))

        # Also add MD5 hashes for the password
        import hashlib
        md5_hash = hashlib.md5(password.encode('utf-8')).hexdigest()
        self.append_colored_output(f"MD5 (小写): {md5_hash}", QColor("cyan"))
        self.append_colored_output(f"MD5 (大写): {md5_hash.upper()}", QColor("cyan"))

        sha1_hash = hashlib.sha1(password.encode('utf-8')).hexdigest()
        self.append_colored_output(f"SHA-1 (小写): {sha1_hash}", QColor("cyan"))
        self.append_colored_output(f"SHA-1 (大写): {sha1_hash.upper()}", QColor("cyan"))

    def direct_extract_file(self):
        """最终解决方案：智能处理文件名和路径问题"""
        key = self.InputKey.toPlainText()
        if not key:
            self.append_colored_output("请先输入密钥", QColor("red"))
            return

        target_file = self.TargetFileCombo.currentText()
        if not target_file:
            self.append_colored_output("请先输入目标文件(-c)", QColor("red"))
            return

        try:
            with zipfile.ZipFile(self.compressedZipPath, 'r') as zip_ref:
                real_files = zip_ref.namelist()
                matched_files = [f for f in real_files if f.lower() == target_file.lower()]

                if not matched_files:
                    self.append_colored_output("\n❌ 压缩包中找不到匹配的文件", QColor("red"))
                    self.append_colored_output("压缩包实际内容:", QColor("cyan"))
                    for f in real_files:
                        self.append_colored_output(f" - {f}", QColor("cyan"))
                    return

                actual_file = matched_files[0]
        except Exception as e:
            self.append_colored_output(f"\n❌ 无法读取压缩包: {str(e)}", QColor("red"))
            return

        key_parts = key.strip().split()
        if len(key_parts) != 3:
            self.append_colored_output("密钥格式不正确，应为3个部分", QColor("red"))
            return

        output_dir = os.path.dirname(os.path.abspath(__file__))
        pure_filename = os.path.basename(actual_file)
        output_path = os.path.join(output_dir, pure_filename)

        counter = 1
        base_name, ext = os.path.splitext(pure_filename)
        while os.path.exists(output_path):
            output_path = os.path.join(output_dir, f"{base_name}_{counter}{ext}")
            counter += 1

        original_dir = os.getcwd()
        os.chdir(output_dir)

        try:
            # 使用引号包裹包含空格的文件名
            def quote_if_has_space(s):
                return f'"{s}"' if ' ' in s else s

            command = ["bkcrack.exe", "-C", quote_if_has_space(self.compressedZipPath),
                       "-c", quote_if_has_space(actual_file), "-k", *key_parts, "-d", quote_if_has_space(pure_filename)]

            self.append_colored_output("正在直接导出文件...", QColor("yellow"))
            self.append_colored_output(f"执行命令: {' '.join(command)}", QColor("yellow"))
            self.append_colored_output(f"文件将导出到: {output_path}", QColor("yellow"))

            process = subprocess.run(command, capture_output=True, text=True, cwd=output_dir)

            self.append_colored_output(process.stdout, QColor("yellow"))
            if process.stderr:
                self.append_colored_output(process.stderr, QColor("red"))

            if os.path.exists(pure_filename):
                if pure_filename != os.path.basename(output_path):
                    os.rename(pure_filename, output_path)
                self.append_colored_output(f"\n✅ 文件已成功导出到: {output_path}", QColor("lightgreen"))
            else:
                self.append_colored_output("\n❌ 导出失败！可能原因:", QColor("red"))
                self.append_colored_output(f"1. 密钥不正确（当前密钥: {' '.join(key_parts)})", QColor("red"))
                self.append_colored_output("2. 压缩包已损坏,如果是两部分，建议第一部分就使用-d", QColor("red"))
                self.append_colored_output("3. 文件权限问题", QColor("red"))

        finally:
            os.chdir(original_dir)

    def update_output_and_check(self, text, output_path):
        self.update_output(text)

        if "Writing deciphered data" in text and os.path.exists(output_path):
            self.append_colored_output(f"\n✅ 文件已成功导出到: {output_path}", QColor("lightgreen"))
        elif "Zip error" in text:
            self.append_colored_output("\n❌ 导出失败！可能原因：", QColor("red"))
            self.append_colored_output("1. 目标文件在压缩包中不存在", QColor("red"))
            self.append_colored_output("2. 密钥不正确", QColor("red"))
            self.append_colored_output("3. 压缩包已损坏", QColor("red"))

    def bind(self):
        self.SelectCompressedFile.clicked.connect(self.select_compressed_file)
        self.CompressedZipInfo.clicked.connect(self.GetCompressedZipInfo)
        self.SelectPlainFile.clicked.connect(self.select_plain_file)
        self.StartAttack.clicked.connect(self.Attack)
        self.ExportZip.clicked.connect(self.DoExportZip)
        self.ExecuteHexButton.clicked.connect(self.execute_hex_command)
        self.ChangePasswordButton.clicked.connect(self.change_password)
        self.OutPutArea.setOpenExternalLinks(True)
        self.ReadZipEntriesButton.clicked.connect(self.read_zip_entries)
        self.DirectExtractButton.clicked.connect(self.direct_extract_file)
        self.RecoverPasswordButton.clicked.connect(self.recover_password)

        self.SelectFilesToCompress.clicked.connect(self.select_files_to_compress)
        self.CompressDeflateButton.clicked.connect(lambda: self.compress_files('deflate'))
        self.CompressStoreButton.clicked.connect(lambda: self.compress_files('store'))
        self.UsePlainZipButton.clicked.connect(self.use_plain_zip_for_attack)
        self.ByteBruteButton.clicked.connect(self.byte_brute_force)
        self.SelectPlainZipButton = PushButton("选择自己压缩的明文压缩包")
        self.SelectPlainZipButton.setMinimumHeight(35)
        self.SelectPlainZipButton.setProperty("execButton", True)
        self.SelectPlainZipButton.setStyleSheet("""
              QPushButton[execButton="true"] {
                  background-color: rgb(197, 0, 99);
                  color: white;
                  border-radius: 5px;
                  border: none;
                  padding: 10px;
                  font-size: 10pt;
                  font-weight: bold;
              }
              QPushButton[execButton="true"]:hover {
                  background-color: rgb(227, 0, 129);
              }
          """)
        self.SelectPlainZipButton.clicked.connect(self.select_existing_plain_zip)

        compress_group = None
        for child in self.findChildren(QGroupBox):
            if child.title() == "创建明文压缩包(-P 可选)":
                compress_group = child
                break

        if compress_group:
            compress_layout = compress_group.layout()
            compress_layout.insertWidget(compress_layout.count() - 1, self.SelectPlainZipButton)

        self.DirectHexAttackButton.clicked.connect(self.direct_hex_attack)

        self.ClearAllButton.clicked.connect(self.clear_all)
        self.StopAttackButton.clicked.connect(self.stop_attack)

    def select_existing_plain_zip(self):
        """选择已有的明文压缩包"""
        file_path, _ = QFileDialog.getOpenFileName(self, "选择明文压缩包", "", "ZIP Files (*.zip);;All Files (*)")
        if file_path:
            self.plainZipPath = file_path
            self.CompressOutputPath.setPlainText(file_path)
            self.append_colored_output(f"已选择明文压缩包(-P): {file_path}", QColor("yellow"))
            self.get_zip_contents(file_path, is_encrypted=False)

    def select_compressed_file(self):
        """选择加密压缩包文件"""
        file_path, _ = QFileDialog.getOpenFileName(self, "选择加密压缩包", "", "ZIP Files (*.zip);;All Files (*)")
        if file_path:
            self.UpdateCompressedFilePath(file_path)
            self.append_colored_output(f"已选择加密压缩包: {file_path}", QColor("yellow"))
            self.get_zip_contents(file_path, is_encrypted=True)

    def select_plain_file(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "选择明文文件", "", "All Files (*)")
        if file_path:
            self.UpdatePlainFilePath(file_path)
            self.append_colored_output(f"已选择明文文件: {file_path}", QColor("yellow"))
            self.auto_fill_offset_from_path(file_path)
            self.PlainTextContent.setPlainText(os.path.basename(file_path))

    def get_zip_contents(self, zip_path, is_encrypted=False):
        try:
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                file_list = zip_ref.namelist()
                if file_list:
                    prefix = "加密" if is_encrypted else "明文"
                    self.append_colored_output(f"{prefix}压缩包内文件列表:", QColor("cyan"))
                    for file in file_list:
                        self.append_colored_output(f" - {file}", QColor("cyan"))

                    self.TargetFileCombo.clear()
                    self.TargetFileCombo.addItems(file_list)
                    if file_list:
                        self.append_colored_output(f"已自动填充目标文件列表，当前选择: {file_list[0]}       (友情提醒:在攻击前请注意这个位置的参数部分)",
                                                   QColor("yellow"))
        except Exception as e:
            self.append_colored_output(f"无法读取压缩包内容: {str(e)}", QColor("red"))

    def read_zip_entries(self):
        """保留此方法以兼容旧代码，但实际功能已整合到get_zip_contents中"""
        zip_path = self.ViewCompressedZip.toPlainText().strip()
        if not zip_path:
            QMessageBox.warning(self, "警告", "请先选择加密压缩包路径")
            return
        self.get_zip_contents(zip_path, is_encrypted=True)

    def GetCompressedZipInfo(self):
        if not self.compressedZipPath:
            self.append_colored_output("请先选择加密压缩包", QColor("red"))
            return

        self.OutPutArea.clear()

        self.append_colored_output("\n=== bkcrack 信息 ===\n", QColor("cyan"))
        command = ["bkcrack.exe", "-L", self.compressedZipPath]
        try:
            result = subprocess.run(command,
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE,
                                    text=True,
                                    encoding='utf-8',
                                    errors='replace')

            if result.returncode == 0:
                self.OutPutArea.insertPlainText(result.stdout)

                store_detected = False
                deflate_detected = False

                if "Store" in result.stdout:
                    self.append_colored_output("检测到加密存储模式", QColor("white"))
                    store_detected = True
                    self.compression_mode = 'store'
                if "Deflate" in result.stdout:
                    self.append_colored_output("检测到加密压缩模式", QColor("white"))
                    deflate_detected = True
                    self.compression_mode = 'deflate'

                if not store_detected and not deflate_detected:
                    self.append_colored_output("未检测到加密存储模式和加密压缩模式", QColor("white"))
                    self.compression_mode = None
            else:
                self.append_colored_output(f"bkcrack命令执行失败:\n{result.stderr}", QColor("red"))
                return
        except Exception as e:
            self.append_colored_output(f"执行bkcrack命令时出错: {str(e)}", QColor("red"))
            return

        try:
            with zipfile.ZipFile(self.compressedZipPath, 'r') as zip_ref:
                file_list = zip_ref.namelist()
                if file_list:
                    self.TargetFileCombo.clear()
                    self.TargetFileCombo.addItems(file_list)
                    self.append_colored_output(f"\n已自动填充目标文件列表，当前选择: {file_list[0]}     (友情提醒:在攻击前请注意这个位置的参数部分)",
                                               QColor("yellow"))
        except Exception as e:
            self.append_colored_output(f"\n无法读取压缩包内容: {str(e)}", QColor("red"))

        self.append_colored_output("\n=== 压缩包元数据信息 ===\n", QColor("cyan"))
        try:
            creator_info = self.detect_zip_creator(self.compressedZipPath)
            self.OutPutArea.insertPlainText(creator_info)
        except Exception as e:
            self.append_colored_output(f"获取元数据失败: {str(e)}", QColor("red"))

    def detect_zip_creator(self, zip_path):
        """检测ZIP文件的创建者信息"""
        version_map = {
            10: "PKZIP 1.0",
            20: "Bandizip 7.06 / Windows自带",
            21: "PKZIP 2.0",
            25: "PKZIP 2.5",
            27: "PKZIP 2.7",
            31: "WinRAR 4.20 / WinRAR 5.70 ",
            45: "PKZIP 4.5",
            46: "PKZIP 4.6",
            50: "PKZIP 5.0",
            62: "PKZIP 6.2",
            63: "7-Zip / 360压缩"
        }

        os_map = {
            0: "MS-DOS和OS/2",
            1: "Amiga",
            2: "OpenVMS",
            3: "UNIX",
            4: "VM/CMS",
            5: "Atari ST",
            6: "OS/2 HPFS",
            7: "Macintosh",
            8: "Z-System",
            9: "CP/M",
            10: "Windows NTFS",
            11: "MVS",
            12: "VSE",
            13: "Acorn Risc",
            14: "VFAT",
            15: "Alternate MVS",
            16: "BeOS",
            17: "Tandem",
            18: "OS/400",
            19: "OS/X (Darwin)"
        }

        try:
            with open(zip_path, 'rb') as f:
                data = f.read()

            signature = b'\x50\x4B\x01\x02'
            index = data.find(signature)
            if index == -1:
                return "未找到 Central Directory Header"

            version_bytes = data[index + 4:index + 6]
            version_value = struct.unpack('<H', version_bytes)[0]

            os_id = version_value >> 8
            version_number = version_value & 0xFF

            software = version_map.get(version_number, f"未知PKZIP版本 (0x{version_number:02X})")
            os_name = os_map.get(os_id, f"未知操作系统 (0x{os_id:02X})")

            zip64_signature = b'\x50\x4B\x06\x06'
            is_zip64 = zip64_signature in data

            info = (
                f"Version Made By: 0x{version_value:04X}\n"
                f" - 操作系统: {os_name}\n"
                f" - 压缩软件(可能): {software}\n"
                f" - ZIP64格式: {'是' if is_zip64 else '否'}\n"
            )
            return info
        except Exception as e:
            return f"解析ZIP元数据时出错: {str(e)}"

    def _get_zip_os_name(self, os_id):
        """获取操作系统名称"""
        os_map = {
            0: "MS-DOS和OS/2",
            1: "Amiga",
            2: "OpenVMS",
            3: "UNIX",
            4: "VM/CMS",
            5: "Atari ST",
            6: "OS/2 HPFS",
            7: "Macintosh",
            8: "Z-System",
            9: "CP/M",
            10: "Windows NTFS",
            11: "MVS",
            12: "VSE",
            13: "Acorn Risc",
            14: "VFAT",
            15: "Alternate MVS",
            16: "BeOS",
            17: "Tandem",
            18: "OS/400",
            19: "OS/X (Darwin)"
        }
        return os_map.get(os_id, f"未知系统(0x{os_id:X})")

    def select_files_to_compress(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择要压缩的文件(用于-P)", "", "All Files (*)")
        if files:
            self.filesToCompress = files
            self.FilesToCompressInput.setPlainText("\n".join(files))
            self.append_colored_output(f"已选择 {len(files)} 个文件用于创建明文压缩包(-P)", QColor("yellow"))

    def compress_files(self, method):
        if not self.filesToCompress:
            self.append_colored_output("请先选择要压缩的文件", QColor("red"))
            return

        first_file = self.filesToCompress[0]
        dir_path = os.path.dirname(first_file)
        output_path = os.path.join(dir_path, f"{os.path.splitext(os.path.basename(first_file))[0]}.zip")

        password = self.CompressPasswordInput.toPlainText()
        if not password:
            self.append_colored_output("警告：未设置密码，将创建无密码压缩包", QColor("orange"))

        self.append_colored_output(f"开始使用 {method} 方法创建明文压缩包(-P)...", QColor("yellow"))

        try:
            compression = zipfile.ZIP_DEFLATED if method == 'deflate' else zipfile.ZIP_STORED
            compresslevel = 6

            file_paths = sorted(self.filesToCompress)

            with zipfile.ZipFile(output_path, 'w',
                                 compression=compression,
                                 compresslevel=compresslevel,
                                 strict_timestamps=False) as zipf:

                for file in file_paths:
                    arcname = os.path.basename(file)
                    if password:
                        zipf.setpassword(password.encode('utf-8'))
                        zip_info = zipfile.ZipInfo.from_file(file, arcname)
                        zip_info.flag_bits = 0x800

                        with open(file, 'rb') as f:
                            data = f.read()
                        zipf.writestr(zip_info, data, compress_type=compression)
                    else:
                        zipf.write(file, arcname=arcname, compress_type=compression)

            self.append_colored_output(f"明文压缩包(-P)创建成功: {output_path}", QColor("lightgreen"))
            self.CompressOutputPath.setPlainText(output_path)
            self.get_zip_contents(output_path, is_encrypted=False)

        except Exception as e:
            self.append_colored_output(f"压缩过程中出错: {str(e)}", QColor("red"))

    def use_plain_zip_for_attack(self):
        plain_zip_path = self.CompressOutputPath.toPlainText()
        if not plain_zip_path:
            self.append_colored_output("请先创建或选择明文压缩包(-P)", QColor("red"))
            return

        self.plainZipPath = plain_zip_path
        self.append_colored_output(f"已设置明文压缩包路径(-P): {plain_zip_path}", QColor("yellow"))

        try:
            with zipfile.ZipFile(plain_zip_path, 'r') as zip_ref:
                file_list = zip_ref.namelist()
                if file_list:
                    file_list.sort()
                    self.PlainTextContent.setPlainText(file_list[0])
                    self.append_colored_output(f"已自动设置明文文件(-p): {file_list[0]}", QColor("yellow"))
                    self.auto_fill_offset_from_path(file_list[0])
        except Exception as e:
            self.append_colored_output(f"无法读取压缩包内容: {str(e)}", QColor("red"))

    def auto_fill_offset_from_path(self, path):
        """改进的自动填充偏移量方法，处理带_plain后缀的情况"""
        filename = os.path.basename(path).lower()
        base, ext = os.path.splitext(filename)
        ext = ext[1:]

        if '_plain' in base:
            main_ext = base.split('_plain')[0]
            combined_ext = f"{main_ext}_plain"
            if combined_ext in self.extension_offset_map:
                offset = self.extension_offset_map[combined_ext]
                self.OffsetInput.setPlainText(offset)
                self.append_colored_output(f"自动填充偏移量(带_plain后缀): {offset}", QColor("yellow"))
                return

        if ext in self.extension_offset_map:
            offset = self.extension_offset_map[ext]
            self.OffsetInput.setPlainText(offset)
            self.append_colored_output(f"自动填充偏移量: {offset}", QColor("yellow"))
            return

        for keyword, offset in self.extension_offset_map.items():
            if keyword in filename:
                self.OffsetInput.setPlainText(offset)
                self.append_colored_output(f"根据关键字 '{keyword}' 自动填充偏移量: {offset}", QColor("yellow"))
                return

    def UpdatePlainFilePath(self, path):
        self.plainFilePath = path
        self.ViewPlainFile.setPlainText(path)

    def UpdateCompressedFilePath(self, path):
        self.compressedZipPath = path
        self.ViewCompressedZip.setPlainText(path)

    def Attack(self):
        target_file = self.TargetFileCombo.currentText().strip()
        plain_file_content = self.PlainTextContent.toPlainText().strip()
        plain_file_path = self.ViewPlainFile.toPlainText().strip()
        plain_zip_path = self.plainZipPath
        offset = self.OffsetInput.toPlainText().strip()

        if not self.compressedZipPath:
            self.append_colored_output("请先选择加密压缩包(-C)", QColor("red"))
            return

        try:
            with zipfile.ZipFile(self.compressedZipPath, 'r') as zip_ref:
                if target_file not in zip_ref.namelist():
                    self.append_colored_output(f"错误：目标文件 '{target_file}' 不在加密压缩包中", QColor("red"))
                    self.append_colored_output("加密压缩包内文件列表:", QColor("cyan"))
                    for file in zip_ref.namelist():
                        self.append_colored_output(f" - {file}", QColor("cyan"))
                    return
        except Exception as e:
            self.append_colored_output(f"无法验证加密压缩包内容: {str(e)}", QColor("red"))
            return

        # 使用引号包裹包含空格的文件名
        def quote_if_has_space(s):
            return f'"{s}"' if ' ' in s else s

        command = ["bkcrack.exe", "-C", quote_if_has_space(self.compressedZipPath),
                   "-c", quote_if_has_space(target_file)]

        if plain_zip_path:
            command.extend(["-P", quote_if_has_space(plain_zip_path)])

            if plain_file_content:
                command.extend(["-p", quote_if_has_space(plain_file_content)])
        elif plain_file_path:
            command.extend(["-p", quote_if_has_space(plain_file_path)])
        else:
            self.append_colored_output("请提供明文文件(-p)或明文压缩包(-P)", QColor("red"))
            return

        if offset:
            command.extend(["-o", offset])

        self.OutPutArea.clear()
        self.append_colored_output("正在执行攻击命令: " + " ".join(command), QColor("yellow"))
        self.append_colored_output("正在进行攻击，请稍等...", QColor("yellow"))

        self.command_thread = CommandThread(" ".join(command))
        self.command_thread.output_signal.connect(self.update_output)
        self.command_thread.start()

    def execute_hex_command(self):
        target_file = self.TargetFileCombo.currentText()
        hex_offset = self.HexOffsetInput.toPlainText()
        hex_pattern = self.HexPatternInput.toPlainText()

        if not all([target_file, hex_offset, hex_pattern]):
            self.append_colored_output("请确保填写了目标文件(-c)、目标文件偏移地址和部分已知明文值", QColor("red"))
            return

        try:
            with zipfile.ZipFile(self.compressedZipPath, 'r') as zip_ref:
                if target_file not in zip_ref.namelist():
                    self.append_colored_output(f"错误：目标文件 '{target_file}' 不在压缩包中", QColor("red"))
                    self.append_colored_output("压缩包内文件列表:", QColor("cyan"))
                    for file in zip_ref.namelist():
                        self.append_colored_output(f" - {file}", QColor("cyan"))
                    return
        except Exception as e:
            self.append_colored_output(f"无法验证压缩包内容: {str(e)}", QColor("red"))
            return

        # 使用引号包裹包含空格的文件名
        def quote_if_has_space(s):
            return f'"{s}"' if ' ' in s else s

        command = ["bkcrack.exe", "-C", quote_if_has_space(self.compressedZipPath),
                   "-c", quote_if_has_space(target_file), "-x", hex_offset, hex_pattern]

        plain_file_path = self.ViewPlainFile.toPlainText()
        plain_zip_path = self.plainZipPath
        plain_file_content = self.PlainTextContent.toPlainText()

        if plain_zip_path:
            command.extend(["-P", quote_if_has_space(plain_zip_path)])

            if plain_file_content:
                command.extend(["-p", quote_if_has_space(plain_file_content)])
        elif plain_file_path:
            command.extend(["-p", quote_if_has_space(plain_file_path)])
        elif plain_file_content:
            try:
                with tempfile.NamedTemporaryFile(mode='w', delete=False) as tmp:
                    tmp.write(plain_file_content)
                    temp_file = tmp.name
                command.extend(["-p", quote_if_has_space(temp_file)])
            except Exception as e:
                self.append_colored_output(f"创建临时明文文件失败: {str(e)}", QColor("red"))
                return
        else:
            self.append_colored_output("请提供明文文件(-p)或明文压缩包(-P)", QColor("red"))
            return

        offset = self.OffsetInput.toPlainText()
        if offset.strip():
            command.extend(["-o", offset.strip()])

        self.OutPutArea.clear()
        self.append_colored_output("正在执行攻击命令: " + " ".join(command), QColor("yellow"))
        self.append_colored_output("正在执行(-x)情况下攻击，请稍等...", QColor("yellow"))

        self.command_thread = CommandThread(" ".join(command))
        if 'temp_file' in locals():
            self.command_thread.set_temp_file(temp_file)
        self.command_thread.output_signal.connect(self.update_output)
        self.command_thread.start()

    def direct_hex_attack(self):
        """直接执行 bkcrack -C attachment.zip -c flag.zip -x 172 504B05060000000001000100 模式的攻击"""
        if not self.compressedZipPath:
            self.append_colored_output("请先选择加密压缩包(-C)", QColor("red"))
            return

        target_file = self.TargetFileCombo.currentText().strip()
        if not target_file:
            self.append_colored_output("请选择目标文件(-c)", QColor("red"))
            return

        hex_offset = self.DirectHexOffsetInput.toPlainText().strip()
        hex_pattern = self.DirectHexPatternInput.toPlainText().strip()
        if not hex_offset or not hex_pattern:
            self.append_colored_output("请填写目标文件偏移地址和部分已知明文值", QColor("red"))
            return

        offsets = hex_offset.split(';')
        patterns = hex_pattern.split(';')

        if len(offsets) != len(patterns):
            self.append_colored_output("偏移地址和已知明文值的数量不匹配", QColor("red"))
            return

        # 使用引号包裹包含空格的文件名
        def quote_if_has_space(s):
            return f'"{s}"' if ' ' in s else s

        command = ["bkcrack.exe", "-C", quote_if_has_space(self.compressedZipPath),
                   "-c", quote_if_has_space(target_file)]

        for offset, pattern in zip(offsets, patterns):
            command.extend(["-x", offset.strip(), pattern.strip()])

        self.OutPutArea.clear()
        self.append_colored_output("正在执行(-x)攻击命令: " + " ".join(command), QColor("yellow"))
        self.append_colored_output("正在进行攻击，请稍等...", QColor("yellow"))

        self.command_thread = CommandThread(" ".join(command))
        self.command_thread.output_signal.connect(self.update_output)
        self.command_thread.start()

    def convert_to_hex(self):
        """将输入内容转换为16进制表示"""
        input_text = self.HexConversionInput.toPlainText().strip()
        if not input_text:
            self.append_colored_output("请输入要转换的内容", QColor("red"))
            return

        try:
            hex_str = input_text.encode('utf-8').hex().upper()

            self.append_colored_output("输入内容: " + input_text, QColor("yellow"))
            self.append_colored_output("16进制表示: " + hex_str, QColor("yellow"))

            clipboard = QApplication.clipboard()
            clipboard.setText(hex_str)
            self.append_colored_output("已复制16进制结果到剪贴板", QColor("yellow"))

        except Exception as e:
            self.append_colored_output(f"转换失败: {str(e)}", QColor("red"))

    def update_output(self, text):
        if "Keys:" in text:
            key = text.split(":", 1)[1].strip()
            self.InputKey.setPlainText(key)
            self.append_colored_output(f"攻击成功，密钥为: {key}", QColor("lightgreen"))
            self.append_colored_output("已自动提取密钥并填入密钥输入框！", QColor("lightgreen"))
            self.command_thread.terminate()
            return
        self.append_colored_output(text, QColor("yellow"))

    def DoExportZip(self):
        key = self.InputKey.toPlainText()
        if not key:
            self.append_colored_output("请先输入密钥", QColor("red"))
            return

        target_file = self.TargetFileCombo.currentText()
        if not target_file:
            self.append_colored_output("请先输入目标文件(-c)", QColor("red"))
            return

        key_parts = key.strip().split()
        if len(key_parts) != 3:
            self.append_colored_output("密钥格式不正确，应为3个部分", QColor("red"))
            return

        # 使用引号包裹包含空格的文件名
        def quote_if_has_space(s):
            return f'"{s}"' if ' ' in s else s

        output_path = os.path.splitext(self.compressedZipPath)[0] + "_NO_PASS.zip"
        command = ["bkcrack.exe", "-C", quote_if_has_space(self.compressedZipPath),
                   "-c", quote_if_has_space(target_file), "-k", *key_parts, "-D", quote_if_has_space(output_path)]

        self.append_colored_output("正在导出无密码压缩包...", QColor("yellow"))
        result = subprocess.run(" ".join(command), shell=True, capture_output=True, text=True)
        self.append_colored_output(result.stdout, QColor("yellow"))

        if os.path.exists(output_path):
            self.append_colored_output(f"导出成功！无密码压缩包路径：{output_path}", QColor("lightgreen"))
        else:
            self.append_colored_output("导出失败，请检查输出信息", QColor("red"))

    def change_password(self):
        key = self.InputKey.toPlainText()
        if not key:
            self.append_colored_output("请先输入密钥", QColor("red"))
            return

        target_file = self.TargetFileCombo.currentText()
        if not target_file:
            self.append_colored_output("请先输入目标文件(-c)", QColor("red"))
            return

        output_zip = self.OutputZipEdit.toPlainText()
        if not output_zip:
            self.append_colored_output("请输入输出zip文件名", QColor("red"))
            return

        new_password = self.NewPasswordEdit.toPlainText()
        if not new_password:
            self.append_colored_output("请输入新密码", QColor("red"))
            return

        key_parts = key.strip().split()
        if len(key_parts) != 3:
            self.append_colored_output("密钥格式不正确，应为3个部分", QColor("red"))
            return

        output_zip = os.path.abspath(output_zip)

        # 使用引号包裹包含空格的文件名
        def quote_if_has_space(s):
            return f'"{s}"' if ' ' in s else s

        command = ["bkcrack.exe", "-C", quote_if_has_space(self.compressedZipPath),
                   "-c", quote_if_has_space(target_file), "-k", *key_parts,
                   "-U", quote_if_has_space(output_zip), new_password]

        self.OutPutArea.clear()
        self.append_colored_output("正在修改密码并导出压缩包...", QColor("yellow"))
        result = subprocess.run(" ".join(command), shell=True, capture_output=True, text=True)
        self.append_colored_output(result.stdout, QColor("yellow"))

        if os.path.exists(output_zip):
            abs_path = os.path.abspath(output_zip)
            self.append_colored_output("\n✅ <b>导出成功！</b>", QColor("lightgreen"))
            self.append_colored_output(f"<b>新密码：</b><span style='color:lightgreen'>{new_password}</span>",
                                       QColor("lightgreen"))
            self.append_colored_output(f"<b>导出位置：</b><span style='color:cyan'>{abs_path}</span>", QColor("lightgreen"))
        else:
            self.append_colored_output("\n❌ <b>导出失败！</b>", QColor("red"))
            self.append_colored_output("请检查以下可能的问题：", QColor("red"))
            self.append_colored_output("1. 密钥是否正确", QColor("red"))
            self.append_colored_output("2. 目标文件路径是否正确", QColor("red"))
            self.append_colored_output("3. 输出路径是否有写入权限", QColor("red"))
            self.append_colored_output("4. 查看上方命令输出获取更多信息", QColor("red"))

    def append_colored_output(self, text, color):
        self.OutPutArea.setTextColor(color)
        self.OutPutArea.append(text)
        self.OutPutArea.setTextColor(QColor("yellow"))

    def append_output(self, text):
        self.OutPutArea.append(f"<span style='color:white;'>{text}</span>")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.resize(1200, 800)
    window.setWindowTitle("bkcrack-gui v0.93  Author: 星辰不及阁下")
    window.show()
    sys.exit(app.exec())