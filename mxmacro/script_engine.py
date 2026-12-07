"""轻量宏脚本引擎（类 AHK 子集，无外部依赖）

为什么自己写而不嵌 Lua：体积小、可控、能直接在编辑里给出中文报错，
而且宏脚本不需要通用语言的全部能力。

语法速览（大小写不敏感，`#` 或 `//` 开头为注释）::

    # 变量
    let x = 10
    let name = "hello"
    x = x + 1

    # 流程
    if x > 3 { move 10 0 } else { move -10 0 }
    while x < 20 { x = x + 1; click left }
    repeat 5 { click }

    # 动作
    move 10 20            # 相对移动
    moveTo 800 600        # 绝对移动
    click                 # 左键单击
    click right 3         # 右键三连
    down left / up left   # 按住 / 松开
    wheel 1 / wheel -1    # 滚轮
    key a                 # 单击按键
    keydown shift / keyup shift
    send ctrl+shift+a     # 组合键
    sleep 100             # 毫秒
    sleepRand 50 150      # 随机延时
    rapid 30              # 连发（每 30ms 一次，需配合 rapidstop）
    rapidstop
    release               # 松开所有键
    call other_macro      # 调用另一个脚本
    log "hi"              # 输出到日志

安全：默认限制 500 万条指令 / 单次执行，避免死循环卡死程序；
`stop()` 可随时中断。
"""
from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass

from .engine import BTN_LEFT, BTN_MIDDLE, BTN_RIGHT, BTN_X1, BTN_X2
from .keys import name_to_vk


# ============================== 词法 =======================================
class Tok:
    __slots__ = ("kind", "val", "line", "col")

    def __init__(self, kind, val, line, col):
        self.kind, self.val, self.line, self.col = kind, val, line, col

    def __repr__(self):
        return f"Tok({self.kind},{self.val!r})"


OPERATORS = ["==", "!=", ">=", "<=", "&&", "||", "+=", "-=", "*=", "/=",
             ">", "<", "=", "+", "-", "*", "/", "%", "!", "&", "|", "~",
             "(", ")", "{", "}", ",", ";", "[", "]"]


class Lexer:
    def __init__(self, src: str):
        self.src = src
        self.i = 0
        self.line = 1
        self.col = 1

    def error(self, msg):
        raise ScriptError(f"第 {self.line} 行第 {self.col} 列：{msg}")

    def _advance(self, n=1):
        for _ in range(n):
            if self.i < len(self.src):
                if self.src[self.i] == "\n":
                    self.line += 1
                    self.col = 1
                else:
                    self.col += 1
                self.i += 1

    def tokens(self) -> list[Tok]:
        out = []
        src = self.src
        while self.i < len(src):
            ch = src[self.i]
            if ch in " \t\r":
                self._advance()
                continue
            if ch == "\n":
                out.append(Tok("NL", "\n", self.line, self.col))
                self._advance()
                continue
            if src.startswith("#", self.i) or src.startswith("//", self.i):
                while self.i < len(src) and src[self.i] != "\n":
                    self._advance()
                continue
            if ch.isdigit() or (ch == "." and self.i + 1 < len(src) and src[self.i + 1].isdigit()):
                num = ""
                while self.i < len(src) and (src[self.i].isdigit() or src[self.i] == "."):
                    num += src[self.i]
                    self._advance()
                out.append(Tok("NUM", float(num) if "." in num else int(num),
                               self.line, self.col))
                continue
            if ch == '"' or ch == "'":
                quote = ch
                self._advance()
                buf = ""
                while self.i < len(src) and src[self.i] != quote:
                    if src[self.i] == "\\" and self.i + 1 < len(src):
                        self._advance()
                        esc = {"n": "\n", "t": "\t", "\\": "\\", '"': '"'}.get(
                            src[self.i], src[self.i])
                        buf += esc
                    else:
                        buf += src[self.i]
                    self._advance()
                if self.i >= len(src):
                    self.error("字符串没有闭合")
                self._advance()
                out.append(Tok("STR", buf, self.line, self.col))
                continue
            if ch == "$" or ch.isalpha() or ch == "_":
                name = ""
                if ch == "$":
                    self._advance()
                while self.i < len(src) and (src[self.i].isalnum() or src[self.i] == "_"):
                    name += src[self.i]
                    self._advance()
                out.append(Tok("ID", name.lower(), self.line, self.col))
                continue
            matched = False
            for op in OPERATORS:
                if src.startswith(op, self.i):
                    out.append(Tok("OP", op, self.line, self.col))
                    self._advance(len(op))
                    matched = True
                    break
            if matched:
                continue
            self.error(f"无法识别的字符 {ch!r}")
        out.append(Tok("EOF", None, self.line, self.col))
        return out


# ============================== 异常 =======================================
class ScriptError(Exception):
    pass


class ScriptStop(Exception):
    pass


# ============================== 语法树 =====================================
@dataclass
class Node:
    kind: str
    a: object = None
    b: object = None
    c: object = None
    line: int = 0


class Parser:
    KEYWORDS = {
        "let", "if", "else", "while", "repeat", "fn", "return", "break",
        "continue", "and", "or", "not", "true", "false",
    }

    def __init__(self, toks):
        self.toks = toks
        self.i = 0

    def peek(self, k=0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else self.toks[-1]

    def error(self, msg, tok=None):
        t = tok or self.peek()
        raise ScriptError(f"第 {t.line} 行：{msg}")

    def next(self):
        t = self.peek()
        self.i += 1
        return t

    def accept(self, kind, val=None):
        t = self.peek()
        if t.kind == kind and (val is None or t.val == val):
            self.i += 1
            return t
        return None

    def expect(self, kind, val=None):
        t = self.accept(kind, val)
        if not t:
            self.error(f"期望 {val or kind}，得到 {self.peek().val!r}")
        return t

    def skip_nl(self):
        while self.peek().kind == "NL" or (self.peek().kind == "OP" and self.peek().val == ";"):
            self.i += 1

    # ---------------- 入口 ----------------
    def parse_program(self) -> list[Node]:
        body = []
        self.skip_nl()
        while self.peek().kind != "EOF":
            body.append(self.parse_stmt())
            self.skip_nl()
        return body

    def parse_block(self) -> list[Node]:
        self.expect("OP", "{")
        body = []
        self.skip_nl()
        while not (self.peek().kind == "OP" and self.peek().val == "}"):
            if self.peek().kind == "EOF":
                self.error("代码块没有闭合（缺少 }）")
            body.append(self.parse_stmt())
            self.skip_nl()
        self.expect("OP", "}")
        return body

    # ---------------- 语句 ----------------
    def parse_stmt(self) -> Node:
        t = self.peek()
        line = t.line

        if t.kind == "ID":
            kw = t.val
            if kw == "let":
                self.next()
                name = self.expect("ID").val
                self.expect("OP", "=")
                return Node("let", name, self.parse_expr(), line=line)
            if kw == "if":
                self.next()
                cond = self.parse_expr()
                self.skip_nl_opt()
                then = self.parse_block()
                self.skip_nl()
                other = None
                if self.peek().kind == "ID" and self.peek().val == "else":
                    self.next()
                    self.skip_nl_opt()
                    if self.peek().kind == "ID" and self.peek().val == "if":
                        other = [self.parse_stmt()]
                    else:
                        other = self.parse_block()
                return Node("if", cond, then, other, line=line)
            if kw == "while":
                self.next()
                cond = self.parse_expr()
                self.skip_nl_opt()
                return Node("while", cond, self.parse_block(), line=line)
            if kw == "repeat":
                self.next()
                count = self.parse_expr()
                self.skip_nl_opt()
                return Node("repeat", count, self.parse_block(), line=line)
            if kw == "fn":
                self.next()
                name = self.expect("ID").val
                params = []
                if self.accept("OP", "("):
                    while not self.accept("OP", ")"):
                        params.append(self.expect("ID").val)
                        if not self.accept("OP", ","):
                            self.expect("OP", ")")
                            break
                self.skip_nl_opt()
                return Node("fn", name, params, self.parse_block(), line=line)
            if kw == "return":
                self.next()
                if self.peek().kind in ("NL", "EOF") or (self.peek().kind == "OP"
                                                        and self.peek().val == "}"):
                    return Node("return", None, line=line)
                return Node("return", self.parse_expr(), line=line)
            if kw == "break":
                self.next()
                return Node("break", line=line)
            if kw == "continue":
                self.next()
                return Node("continue", line=line)

            # 赋值语句 a = b / a += b
            nxt = self.peek(1)
            if nxt.kind == "OP" and nxt.val in ("=", "+=", "-=", "*=", "/="):
                self.next()
                op = self.next().val
                return Node("assign", kw, (op, self.parse_expr()), line=line)

            # 命令 / 函数调用
            return self.parse_call_stmt()

        if t.kind == "OP" and t.val == "{":
            return Node("block", self.parse_block(), line=line)

        # 允许裸表达式语句（比如 random() 之类）
        return Node("expr", self.parse_expr(), line=line)

    def skip_nl_opt(self):
        if self.peek().kind == "NL":
            self.skip_nl()

    def parse_call_stmt(self) -> Node:
        name_tok = self.expect("ID")
        name = name_tok.val
        # 括号形式：click(1, 2)
        if self.accept("OP", "("):
            args = []
            if not self.accept("OP", ")"):
                while True:
                    args.append(self.parse_expr())
                    if self.accept("OP", ","):
                        continue
                    self.expect("OP", ")")
                    break
            return Node("cmd", name, args, line=name_tok.line)
        # 裸词形式：click left 3 / send ctrl+shift+a / move 10 -5   直到行尾
        args: list[Node] = []
        while True:
            t = self.peek()
            # 负数字面量：-5 视为参数而不是运算符
            if t.kind == "OP" and t.val == "-" and self.peek(1).kind == "NUM":
                self.next()
                num = self.next()
                args.append(Node("num", -num.val, line=num.line))
                continue
            if t.kind not in ("NUM", "STR", "ID"):
                break
            if t.kind == "ID" and t.val in self.KEYWORDS:
                break
            # foo(...) 这种带括号的当表达式求值（log(a*2) / call f(1,2)）
            if t.kind == "ID" and self.peek(1).kind == "OP" and self.peek(1).val == "(":
                if args:      # 已经吃过裸参数（call f(1) 的 call + f(1)）
                    args.append(self.parse_expr())
                    continue
                args.append(self.parse_expr())
                continue
            if t.kind == "ID":
                args.append(Node("ident", t.val, line=t.line))
            elif t.kind == "NUM":
                args.append(Node("num", t.val, line=t.line))
            else:
                args.append(Node("str", t.val, line=t.line))
            self.next()
            # 组合键写法：ctrl+shift+a 粘成一个参数
            while (self.peek().kind == "OP" and self.peek().val == "+"
                   and self.peek(1).kind in ("ID", "NUM") and args
                   and args[-1].kind in ("str", "ident")):
                self.next()
                nxt = self.next()
                base = args[-1].a
                args[-1] = Node("str", f"{base}+{nxt.val}", line=nxt.line)
        # call foo(1, 2) 这种命令 + 括号参数
        if args and self.peek().kind == "OP" and self.peek().val == "(":
            self.next()
            if not self.accept("OP", ")"):
                while True:
                    args.append(self.parse_expr())
                    if self.accept("OP", ","):
                        continue
                    self.expect("OP", ")")
                    break
        return Node("cmd", name, args, line=name_tok.line)

    # ---------------- 表达式 ----------------
    def parse_expr(self):
        return self.parse_or()

    def parse_or(self):
        left = self.parse_and()
        while (self.peek().kind == "OP" and self.peek().val in ("||", "|")) or \
              (self.peek().kind == "ID" and self.peek().val == "or"):
            self.next()
            left = Node("bin", "||", left, self.parse_and())
        return left

    def parse_and(self):
        left = self.parse_cmp()
        while (self.peek().kind == "OP" and self.peek().val in ("&&", "&")) or \
              (self.peek().kind == "ID" and self.peek().val == "and"):
            self.next()
            left = Node("bin", "&&", left, self.parse_cmp())
        return left

    def parse_cmp(self):
        left = self.parse_add()
        while self.peek().kind == "OP" and self.peek().val in (
                "==", "!=", ">", "<", ">=", "<="):
            op = self.next().val
            left = Node("bin", op, left, self.parse_add())
        return left

    def parse_add(self):
        left = self.parse_mul()
        while self.peek().kind == "OP" and self.peek().val in ("+", "-"):
            op = self.next().val
            left = Node("bin", op, left, self.parse_mul())
        return left

    def parse_mul(self):
        left = self.parse_unary()
        while self.peek().kind == "OP" and self.peek().val in ("*", "/", "%"):
            op = self.next().val
            left = Node("bin", op, left, self.parse_unary())
        return left

    def parse_unary(self):
        t = self.peek()
        if t.kind == "OP" and t.val in ("-", "!", "~"):
            self.next()
            operand = self.parse_unary()
            if t.val == "-" and operand.kind == "num":
                return Node("num", -operand.a, line=t.line)
            return Node("un", t.val, operand, line=t.line)
        if t.kind == "ID" and t.val == "not":
            self.next()
            return Node("un", "!", self.parse_unary(), line=t.line)
        return self.parse_primary()

    def parse_primary(self):
        t = self.next()
        if t.kind == "NUM":
            return Node("num", t.val, line=t.line)
        if t.kind == "STR":
            return Node("str", t.val, line=t.line)
        if t.kind == "ID":
            if t.val == "true":
                return Node("num", 1, line=t.line)
            if t.val == "false":
                return Node("num", 0, line=t.line)
            # 函数调用
            if self.peek().kind == "OP" and self.peek().val == "(":
                self.next()
                args = []
                if not self.accept("OP", ")"):
                    while True:
                        args.append(self.parse_expr())
                        if self.accept("OP", ","):
                            continue
                        self.expect("OP", ")")
                        break
                return Node("call", t.val, args, line=t.line)
            return Node("var", t.val, line=t.line)
        if t.kind == "OP" and t.val == "(":
            e = self.parse_expr()
            self.expect("OP", ")")
            return e
        hint = ""
        if t.kind == "OP":
            hint = "（裸词命令的参数只接受单个值；要写表达式请加括号，如 log(a * b + 1)）"
        self.error(f"表达式里出现意外的 {t.val!r}{hint}", t)


# ============================== 执行 =======================================
MOUSE_BUTTONS = {
    "left": BTN_LEFT, "l": BTN_LEFT, "左": BTN_LEFT,
    "right": BTN_RIGHT, "r": BTN_RIGHT, "右": BTN_RIGHT,
    "middle": BTN_MIDDLE, "mid": BTN_MIDDLE, "m": BTN_MIDDLE, "中": BTN_MIDDLE,
    "x1": BTN_X1, "侧1": BTN_X1, "x2": BTN_X2, "侧2": BTN_X2,
}


class Interpreter:
    """在独立线程执行脚本；`stop_event` 可随时打断。"""

    MAX_OPS = 5_000_000          # 单次执行指令上限，防死循环

    def __init__(self, engine, log=print):
        self.engine = engine
        self.log = log
        self.vars: dict[str, object] = {}
        self.funcs: dict[str, tuple[list[str], list[Node]]] = {}
        self.stop_event = threading.Event()
        self.ops = 0
        self.sleep_scale = 1.0   # 播放倍速（<1 更快）

    # ---------------- 公共 ----------------
    def run(self, source: str, args: dict | None = None):
        toks = Lexer(source).tokens()
        body = Parser(toks).parse_program()
        self.vars = dict(args or {})
        self.ops = 0
        if self.stop_event.is_set():
            raise ScriptStop()
        self._collect_funcs(body)
        self._exec_block(body)

    def stop(self):
        self.stop_event.set()

    def _tick(self):
        self.ops += 1
        if self.ops > self.MAX_OPS:
            raise ScriptError(f"脚本执行超过 {self.MAX_OPS} 条指令，可能是死循环")
        if self.stop_event.is_set():
            raise ScriptStop()

    def _sleep(self, ms: float):
        if ms <= 0:
            return
        end = time.perf_counter() + ms / 1000.0 * self.sleep_scale
        while time.perf_counter() < end:
            if self.stop_event.is_set():
                raise ScriptStop()
            remain = end - time.perf_counter()
            if remain <= 0:
                break
            time.sleep(min(remain, 0.002))

    # ---------------- 语句执行 ----------------
    def _collect_funcs(self, body):
        for n in body:
            if n.kind == "fn":
                self.funcs[n.a] = (n.b, n.c)

    def _exec_block(self, body):
        for stmt in body:
            self._exec_stmt(stmt)

    def _exec_stmt(self, n: Node):
        self._tick()
        k = n.kind
        if k == "let":
            self.vars[n.a] = self._eval(n.b)
        elif k == "assign":
            name = n.a
            op, expr = n.b
            val = self._eval(expr)
            if op == "=":
                self.vars[name] = val
            else:
                cur = self.vars.get(name, 0)
                if op == "+=":
                    self.vars[name] = _num(cur) + _num(val)
                elif op == "-=":
                    self.vars[name] = _num(cur) - _num(val)
                elif op == "*=":
                    self.vars[name] = _num(cur) * _num(val)
                elif op == "/=":
                    d = _num(val)
                    self.vars[name] = _num(cur) / d if d else 0
        elif k == "if":
            if _truthy(self._eval(n.a)):
                self._exec_block(n.b)
            elif n.c:
                self._exec_block(n.c)
        elif k == "while":
            guard = 0
            while _truthy(self._eval(n.a)):
                self._exec_block(n.b)
                guard += 1
                if guard > 1_000_000:
                    raise ScriptError("while 循环超过 100 万次，已中止")
        elif k == "repeat":
            count = int(_num(self._eval(n.a)))
            for _ in range(max(0, count)):
                self._exec_block(n.b)
        elif k == "block":
            self._exec_block(n.a)
        elif k == "fn":
            self.funcs[n.a] = (n.b, n.c)
        elif k == "return":
            raise _Return(self._eval(n.a) if n.a else None)
        elif k == "break":
            raise _Break()
        elif k == "continue":
            raise _Continue()
        elif k == "cmd":
            self._exec_cmd(n.a, [self._eval(x) for x in n.b])
        elif k == "expr":
            self._eval(n.a)
        else:
            raise ScriptError(f"未知语句 {k}")

    # ---------------- 命令 ----------------
    def _exec_cmd(self, name: str, args: list):
        eng = self.engine
        if name in self.funcs:
            params, body = self.funcs[name]
            saved = {p: self.vars.get(p) for p in params}
            for i, p in enumerate(params):
                self.vars[p] = args[i] if i < len(args) else 0
            try:
                self._exec_block(body)
            except _Return:
                pass
            finally:
                for p, v in saved.items():
                    if v is None:
                        self.vars.pop(p, None)
                    else:
                        self.vars[p] = v
            return

        if name in ("move", "mover", "相对移动"):
            eng.move_r(int(_num(_arg(args, 0))), int(_num(_arg(args, 1))))
        elif name in ("moveto", "movet", "移动"):
            eng.move_to(int(_num(_arg(args, 0))), int(_num(_arg(args, 1))))
        elif name in ("click", "单击"):
            btn = MOUSE_BUTTONS.get(str(_arg(args, 0, "left")).lower(), BTN_LEFT)
            count = int(_num(_arg(args, 1, 1)))
            eng.click(btn, count)
        elif name in ("down", "按下"):
            eng.btn_down(MOUSE_BUTTONS.get(str(_arg(args, 0, "left")).lower(), BTN_LEFT))
        elif name in ("up", "松开"):
            eng.btn_up(MOUSE_BUTTONS.get(str(_arg(args, 0, "left")).lower(), BTN_LEFT))
        elif name in ("wheel", "滚轮"):
            eng.wheel(int(_num(_arg(args, 0, 1))) * 120)
        elif name in ("key", "按键"):
            vk = _vk(_arg(args, 0, ""))
            if vk:
                eng.key_press(vk, int(_num(_arg(args, 1, 1))))
        elif name == "keydown":
            vk = _vk(_arg(args, 0, ""))
            if vk:
                eng.key_down(vk)
        elif name == "keyup":
            vk = _vk(_arg(args, 0, ""))
            if vk:
                eng.key_up(vk)
        elif name in ("send", "组合键"):
            self._send(str(_arg(args, 0, "")))
        elif name in ("sleep", "延时"):
            self._sleep(_num(_arg(args, 0, 0)))
        elif name in ("sleeprand", "随机延时"):
            self._sleep(random.uniform(_num(_arg(args, 0, 0)), _num(_arg(args, 1, 0))))
        elif name == "rapid":
            eng.rapidfire_start(vk=0, btn=BTN_LEFT,
                                period_us=int(_num(_arg(args, 0, 30))) * 1000)
        elif name == "rapidstop":
            eng.rapidfire_stop()
        elif name == "release":
            eng.release_all()
        elif name in ("log", "print"):
            # 允许 log(a, b, c) 多参数
            self.log(" ".join(_fmt(a) for a in args) if len(args) > 1 else _fmt(_arg(args, 0, "")))
        elif name == "call":
            target = str(_arg(args, 0, ""))
            if target in self.funcs:
                self._exec_cmd(target, [])
            else:
                self.log(f"[script] 找不到子脚本 {target}")
        elif name == "random":
            return random.randint(int(_num(_arg(args, 0, 0))),
                                  int(_num(_arg(args, 1, 100))))
        elif name == "waitfor":
            self._sleep(_num(_arg(args, 0, 0)))
        else:
            raise ScriptError(f"未知命令 {name}")

    def _send(self, spec: str):
        codes = []
        for part in [p.strip() for p in spec.split("+") if p.strip()]:
            vk = _vk(part)
            if vk:
                codes.append(vk)
        for vk in codes:
            self.engine.key_down(vk)
        for vk in reversed(codes):
            self.engine.key_up(vk)

    # ---------------- 表达式求值 ----------------
    def _eval(self, n: Node):
        self._tick()
        k = n.kind
        if k == "num":
            return n.a
        if k == "str":
            return n.a
        if k == "var":
            return self.vars.get(n.a, 0)
        if k == "ident":
            # 裸参数：变量优先，否则当字符串（click right / key a）
            return self.vars.get(n.a, n.a)
        if k == "un":
            v = self._eval(n.b)
            if n.a == "-":
                return -_num(v)
            if n.a == "!":
                return 0 if _truthy(v) else 1
            if n.a == "~":
                return ~int(_num(v))
        if k == "bin":
            op = n.a
            if op in ("&&", "||"):
                l = _truthy(self._eval(n.b))
                if op == "&&":
                    return 1 if (l and _truthy(self._eval(n.c))) else 0
                return 1 if (l or _truthy(self._eval(n.c))) else 0
            l = self._eval(n.b)
            r = self._eval(n.c)
            if op == "+":
                if isinstance(l, str) or isinstance(r, str):
                    return str(l) + str(r)
                return _num(l) + _num(r)
            if op == "-":
                return _num(l) - _num(r)
            if op == "*":
                return _num(l) * _num(r)
            if op == "/":
                d = _num(r)
                return (_num(l) / d) if d else 0
            if op == "%":
                d = _num(r)
                return (_num(l) % d) if d else 0
            if op == "==":
                return 1 if l == r else 0
            if op == "!=":
                return 1 if l != r else 0
            if op == ">":
                return 1 if _num(l) > _num(r) else 0
            if op == "<":
                return 1 if _num(l) < _num(r) else 0
            if op == ">=":
                return 1 if _num(l) >= _num(r) else 0
            if op == "<=":
                return 1 if _num(l) <= _num(r) else 0
        if k == "call":
            fname = n.a
            args = [self._eval(x) for x in n.b]
            if fname in ("random", "rand"):
                return random.randint(int(_num(_arg(args, 0, 0))),
                                      int(_num(_arg(args, 1, 100))))
            if fname in ("abs",):
                return abs(_num(_arg(args, 0, 0)))
            if fname in ("min",):
                return min(_num(a) for a in args) if args else 0
            if fname in ("max",):
                return max(_num(a) for a in args) if args else 0
            if fname in ("int",):
                return int(_num(_arg(args, 0, 0)))
            if fname in ("str",):
                return str(_arg(args, 0, ""))
            if fname in ("len",):
                return len(str(_arg(args, 0, "")))
            if fname in ("time",):
                return time.time()
            if fname == "sleep":
                self._sleep(_num(_arg(args, 0, 0)))
                return 0
            if fname in self.funcs:
                params, body = self.funcs[fname]
                saved = {p: self.vars.get(p) for p in params}
                for i, p in enumerate(params):
                    self.vars[p] = args[i] if i < len(args) else 0
                try:
                    self._exec_block(body)
                except _Return as r:
                    return r.value
                finally:
                    for p, v in saved.items():
                        if v is None:
                            self.vars.pop(p, None)
                        else:
                            self.vars[p] = v
                return 0
            raise ScriptError(f"未知函数 {fname}")
        raise ScriptError(f"无法求值的表达式 {k}")


# ============================== 辅助 =======================================
class _Break(Exception):
    pass


class _Continue(Exception):
    pass


class _Return(Exception):
    def __init__(self, value):
        self.value = value


def _fmt(v):
    """日志输出：整数值不要显示成 7.0"""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _truthy(v):
    if isinstance(v, str):
        return len(v) > 0
    return bool(_num(v))


def _arg(args, i, default=None):
    if i < len(args):
        return args[i]
    return default


def _vk(token) -> int:
    """把 "a" / "shift" / "f1" / "鼠标左键" 转成虚拟键码"""
    if isinstance(token, (int, float)):
        return int(token)
    name = str(token).strip()
    if not name:
        return 0
    vk = name_to_vk(name)
    if vk:
        return vk
    if len(name) == 1:
        return ord(name.upper())
    return name_to_vk(name.capitalize()) or 0


# ============================== 对外封装 ===================================
class ScriptRunner(threading.Thread):
    """在后台线程跑脚本，异常通过 on_error 回调给 UI"""

    def __init__(self, engine, source, log=print, on_done=None, on_error=None):
        super().__init__(daemon=True)
        self.interp = Interpreter(engine, log=log)
        self.source = source
        self.on_done = on_done
        self.on_error = on_error

    def run(self):
        try:
            self.interp.run(self.source)
            if self.on_done:
                self.on_done()
        except ScriptStop:
            if self.on_done:
                self.on_done()
        except ScriptError as e:
            if self.on_error:
                self.on_error(str(e))
        except Exception as e:      # noqa: BLE001 - 保护 GUI 线程
            if self.on_error:
                self.on_error(f"{type(e).__name__}: {e}")

    def stop(self):
        self.interp.stop()


def check_syntax(source: str) -> str | None:
    """编辑器里实时检查用：返回 None 表示没问题，否则返回错误文本"""
    try:
        Lexer(source).tokens()
        Parser(Lexer(source).tokens()).parse_program()
        return None
    except ScriptError as e:
        return str(e)
    except Exception as e:      # noqa: BLE001
        return f"{type(e).__name__}: {e}"
