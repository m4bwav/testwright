# harvestwright: 2607.22883 https://arxiv.org/abs/2607.22883 tier - 2026-12-22
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tw  # noqa: E402

SHOP = '''"""Prices and baskets."""
RATE = 0.2


class Basket(Base):
    """What a customer wants to buy."""
    limit: int = 20

    def __init__(self, owner):
        self.owner = owner

    def add(self, item, count=1):
        """Put `count` of an item in."""
        self.items[item] = secret_add_body

    # The sum before tax.
    # Free items count as 0.
    @cached
    def total(
        self,
        tax=RATE,
    ) -> float:
        """Sum of all prices.

        >>> Basket("a").total()
        0
        """
        # secret comment
        secret_total_body = 1
        return secret_total_body


@cached
def one_line(x='ä',
             y=2): return secret_one_line


async def fetch(url, *, retries=3):  # secret trailing note
    secret_fetch_body = await get(url)

    def total():
        return secret_inner
    return secret_fetch_body
'''
CART = '''// Everything about the cart.
export class Cart {
  /** Adds a line; the same id twice adds up. */
  public add(id: string, count = 1): void {
    if (count < 1) { throw new Error("secret } { brace"); }
    this.secretBody += count;
  }
}

/** Euro as text, "1.234,50". */
export function euro(cents: number, sign = true): string {
  const secretBody = `${cents} } `;
  return secretBody;
}

export const half = (n: number): number => n / secretHalf;
const later = async (id: string) => {
  await secretLater(id);
};
euro(5);
'''


class Spec(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name).resolve()

    def write(self, name, text):
        p = self.d / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p.as_posix()

    def tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tw.main(["spec", *args])
        return code, out.getvalue(), err.getvalue()

    def test_python_method(self):
        code, out, _ = self.tool(self.write("shop.py", SHOP) + "::Basket.total")
        self.assertEqual(code, 0)
        self.assertNotIn("secret", out)
        for want in ("Module: Prices and baskets.", "class Basket(Base):", '"""What a customer wants to buy."""', "limit: int = 20", "def add(self, item, count=1)    # Put `count` of an item in.",
                     "# The sum before tax.", "# Free items count as 0.", "@cached", "tax=RATE,", ") -> float", '>>> Basket("a").total()'):
            self.assertIn(want, out)

    def test_python_functions_and_a_whole_class(self):
        f = self.write("shop.py", SHOP)
        code, out, _ = self.tool(f + "::one_line", f + "::fetch", f + "::Basket", "--json")
        self.assertEqual(code, 0)
        self.assertNotIn("secret", out)
        one, fetch, basket = json.loads(out)
        self.assertEqual(one["signature"].splitlines(), ["@cached", "def one_line(x='ä',", "             y=2)"])
        self.assertEqual(fetch["signature"], "async def fetch(url, *, retries=3)")
        self.assertEqual([m[0].split("(")[0] for m in basket["class"]["methods"]], ["def __init__", "def add", "@cached\ndef total"])
        for name, silent in (("one_line", True), ("Basket.__init__", True), ("Basket.total", False), ("Basket", False)):
            self.assertEqual("No documentation here" in self.tool(f + "::" + name)[1], silent, name)

    def test_python_overloads(self):
        f = self.write("size.py", '''import typing


@typing.overload
def size(x: int) -> int: ...
@typing.overload
def size(x: str) -> str: ...
def size(x):
    """How big it is."""
    return secret


class Box:
    @overload
    def get(self, k: int) -> int: ...

    def get(self, k):
        """What lies there."""
        return secret
''')
        size, box = json.loads(self.tool(f + "::size", f + "::Box.get", "--json")[1])
        self.assertEqual((size["doc"], size["signature"].splitlines()),
                         ("How big it is.", ["@typing.overload", "def size(x: int) -> int", "@typing.overload", "def size(x: str) -> str", "def size(x)"]))
        self.assertEqual((box["doc"], box["signature"].splitlines(), box["class"]["methods"]), ("What lies there.", ["@overload", "def get(self, k: int) -> int", "def get(self, k)"], []))

    def test_typescript(self):
        f = self.write("src/cart.ts", CART)
        for name, want in (("add", ["class Cart", "/** Adds a line; the same id twice adds up. */", "public add(id: string, count = 1): void"]),
                           ("euro", ['/** Euro as text, "1.234,50". */', "export function euro(cents: number, sign = true): string"]),
                           ("half", ["export const half = (n: number): number"]), ("later", ["const later = async (id: string)"])):
            code, out, err = self.tool(f + "::" + name)
            self.assertEqual(code, 0, err)
            self.assertNotIn("secret", out, name)
            for w in want:
                self.assertIn(w, out)
            self.assertEqual("No documentation here" in out, name in ("half", "later"), name)

    def test_csharp(self):
        f = self.write("Rules.cs", '''namespace Game {
    public static class Rules
    {
        /// <summary>Half of it, rounded down.</summary>
        public static int Half(int n) => n / Secret;

        [Pure]
        public static List<int> Split(int n,
                                      int parts)
        {
            return secret(n);
        }
    }
}
''')
        code, out, _ = self.tool(f + "::Half", f + "::Split")
        self.assertEqual(code, 0)
        self.assertNotIn("ecret", out)
        for want in ("class Rules", "<summary>Half of it", "public static int Half(int n)", "[Pure]", "public static List<int> Split(int n, int parts)"):
            self.assertIn(want, out)
        self.assertEqual(out.count("No documentation here"), 1)             # an attribute is none

    def test_other_languages_with_braces(self):
        for file, name, text, want in (
                ("a.go", "Half", "// Half rounds down.\nfunc (c *Cart) Half(n int) (int, error) {\n\treturn n / secret, nil\n}\n", ["// Half rounds down.", "func (c *Cart) Half(n int) (int, error)"]),
                ("a.rs", "longer", "/// The longer name.\npub fn longer<'a>(x: &'a str, y: &'a str) -> &'a str {\n    let secret = '{';\n    x\n}\n",
                 ["/// The longer name.", "pub fn longer<'a>(x: &'a str, y: &'a str) -> &'a str"]),
                ("a.cpp", "total", "// Sum in cents.\ntemplate <typename T>\nint Cart<T>::total(double tax) const {\n    return secret;\n}\n", ["// Sum in cents.", "template <typename T>", "int Cart<T>::total(double tax) const"]),
                ("a.kt", "total", "class Cart(val owner: String) {\n    /** Sum in cents. */\n    fun total(tax: Double = 0.2): Long {\n        return secret\n    }\n}\n",
                 ["class Cart(val owner: String)", "/** Sum in cents. */", "fun total(tax: Double = 0.2): Long"]),
                ("b.rs", "half", "/// Half of it.\npub fn half<T: Into<Vec<u8>>, F: Fn(i32) -> i32>(x: T, f: F) -> Result<(), Box<dyn Error>> {\n    secret(x)\n}\n",
                 ["/// Half of it.", "pub fn half<T: Into<Vec<u8>>, F: Fn(i32) -> i32>(x: T, f: F) -> Result<(), Box<dyn Error>>\n"]),
                ("b.go", "conv", "// Reads it.\nfunc conv(s string) (interface{}, error) {\n\treturn secret, nil\n}\n", ["// Reads it.", "func conv(s string) (interface{}, error)\n"]),
                ("c.go", "Get", "// What lies there.\nfunc (b *Box) Get(k string) interface{} {\n\treturn secret\n}\n", ["// What lies there.", "func (b *Box) Get(k string) interface{}\n"]),
                ("a.swift", "run", "/// Runs it.\nfunc run<R, E: Error>(_ f: () throws(E) -> R) throws(E) -> (Int, R) {\n    return secret\n}\n",
                 ["/// Runs it.", "func run<R, E: Error>(_ f: () throws(E) -> R) throws(E) -> (Int, R)\n"]),
                ("b.kt", "second", "// The one after the first.\nfun <T> List<T>.second(): T {\n    return secret\n}\n", ["// The one after the first.", "fun <T> List<T>.second(): T\n"]),
                ("b.cpp", "Opt", "struct Help : Opt {\n    Help(bool &x)\n    :   Opt([&](bool f) { secret(); })\n    {\n    }\n};\n\n// One choice.\nint Opt(int x) {\n    return secret;\n}\n",
                 ["// One choice.", "int Opt(int x)\n"]),
                ("A.cs", "Make", "class A {\n    // A fresh one.\n    static T Make<T>(int n) where T : new() {\n        return secret;\n    }\n}\n", ["// A fresh one.", "static T Make<T>(int n) where T : new()"]),
                ("a.js", "path", "app.get(path(a), (request) => {\n  secret();\n});\napp.path(a, (request) => {\n  secret();\n});\n\n// Where it lies.\nfunction path(x) {\n  return secret;\n}\n", ["// Where it lies.", "function path(x)"])):
            code, out, err = self.tool(self.write(file, text) + "::" + name)
            self.assertEqual(code, 0, err)
            self.assertNotIn("secret", out, file)
            for w in want:
                self.assertIn(w, out)

    def test_one_row_per_language(self):
        for file, name, lines, text, want in (
                ("A.java", "total", 3, "class Cart extends Base {\n    /** Sum in cents. */\n    @Override\n    public long total(double tax) throws IOException {\n        return secret;\n    }\n}\n",
                 ["class Cart extends Base", "/** Sum in cents. */", "@Override", "public long total(double tax) throws IOException\n"]),
                ("a.php", "total", 3, "<?php\nclass Cart {\n    /** Sum in cents. */\n    public function total(float $tax = 0.2): ?int {\n        return $secret;\n    }\n}\n",
                 ["class Cart", "/** Sum in cents. */", "public function total(float $tax = 0.2): ?int\n"]),
                ("a.scala", "total", 2, "object Cart {\n  // Sum in cents.\n  def total(tax: Double): Long =\n    secret(tax)\n\n  def secretNext(x: Int) = x\n}\n", ["object Cart", "// Sum in cents.", "def total(tax: Double): Long\n"]),
                ("a.dart", "half", 1, "class Cart {\n  /// Half of it, or nothing.\n  int? half(int n, {bool up = false}) => secret(n);\n}\n", ["class Cart", "/// Half of it, or nothing.", "int? half(int n, {bool up = false})\n"]),
                ("a.c", "half", 5, "int half(int n);\n\n// Half of it.\nstatic int\nhalf(int n)\n{\n    return n / secret;\n}\nint x = half(3);\n", ["// Half of it.", "static int half(int n)\n"]),
                ("B.cs", "Find", 5, "class A {\n    // The one asked for, or null.\n    static Card? Find(string id)\n    {\n        var s = @\"} \\\";\n        return secret ? Find(id) : null;\n    }\n}\n",
                 ["// The one asked for, or null.", "static Card? Find(string id)\n"]),
                ("C.cs", "Both", 1, "class A {\n    // Two at once.\n    static (int a, int b) Both(int n) => secret(n);\n}\n", ["// Two at once.", "static (int a, int b) Both(int n)\n"]),
                ("b.js", "split", 1, "/* Cuts it. */\nconst split = (s) => s.split(/[{\"'\\/]/g).map(secret);\nconst next = 1;\n", ["/* Cuts it. */", "const split = (s)\n"]),
                ("c.ts", "keys", 3, "// Its keys.\nfunction keys(o: { [k: string]: number } = {}): { n: number } {\n  return secret;\n}\n", ["// Its keys.", "function keys(o: { [k: string]: number } = {}): { n: number }\n"])):
            code, out, err = self.tool(self.write(file, text) + "::" + name)
            self.assertEqual(code, 0, err)
            self.assertNotIn("secret", out, file)
            self.assertIn(f"::{name}: {lines} lines, body left out", out)
            for w in want:
                self.assertIn(w, out, file)

    def test_what_only_looks_like_the_function(self):
        for file, name, lines, text, want in (
                ("d.go", "Map", 3, "// Applies it.\nfunc Map[T any, R any](xs []T, f func(T) R) []R {\n\treturn secret\n}\n", ["// Applies it.", "func Map[T any, R any](xs []T, f func(T) R) []R\n"]),
                ("e.go", "Cart.Total", 3, "func (b *Box) Total() int {\n\treturn secret\n}\n\n// Of the cart.\nfunc (c *Cart) Total() int {\n\treturn secret\n}\n",
                 ["// Of the cart.", "func (c *Cart) Total() int\n"]),
                ("c.rs", "half", 6, "/// Half of it.\npub fn half<T>(x: T) -> T\nwhere\n    T: Into<u8>,\n{\n    secret\n}\n", ["/// Half of it.", "pub fn half<T>(x: T) -> T where T: Into<u8>,\n"]),
                ("c.kt", "total", 3, "val a = total(1.0) { secret }\n\ninterface I {\n    fun total(tax: Double): Long\n    fun next(): Long { return secret }\n}\n"
                 "class C : I {\n    // The sum.\n    override fun <T> total(tax: T): Long {\n        return secret\n    }\n}\n", ["class C : I", "// The sum.", "override fun <T> total(tax: T): Long\n"]),
                ("d.ts", "keys", 3, "const a = ok ? keys(1) : { n: secret };\nconst b = ok ? api.keys(1) : { n: secret };\ninterface Shop {\n  keys(n: number): number;\n}\n"
                 "class Real {\n  // Its keys.\n  keys(n: number): number {\n    return secret;\n  }\n}\n", ["class Real", "// Its keys.", "keys(n: number): number\n"]),
                ("c.js", "half", 1, "run({ half: (n) => n / secret })\nconst other = 1\nconst more = 2\n", ["run({ half: (n)\n"]),
                ("c.cpp", "total", 3, "struct C {\n    C(int n)\n        : base(n),\n          total(n) {\n        secret();\n    }\n    // The sum.\n    int total(int n) {\n        return secret;\n    }\n};\n",
                 ["// The sum.", "int total(int n)\n"]),
                ("d.cpp", "C", 3, "struct C {\n    // Sets it up.\n    C(int n) noexcept : a{n}, b{secret} {\n        secret();\n    }\n};\n", ["// Sets it up.", "C(int n) noexcept\n"]),
                ("e.cpp", "size", 3, "struct A {\n    virtual int size() = 0;\n};\nstruct B : A {\n    // How many.\n    int size() {\n        return secret;\n    }\n};\n", ["struct B : A", "// How many."]),
                ("f.cpp", "size", 1, "struct A {\n    // To be filled in.\n    virtual int size() const = 0;\n};\nint secret;\n", ["// To be filled in.", "virtual int size() const\n"])):
            code, out, err = self.tool(self.write(file, text) + "::" + name)
            self.assertEqual(code, 0, err)
            self.assertNotIn("secret", out, file)
            self.assertIn(f"::{name}: {lines} lines, body left out", out)
            for w in want:
                self.assertIn(w, out, file)

    def test_one_name_several_times(self):
        f = self.write("A.java", "class A {\n    int f(int a) { return secret; }\n    int f(String a) { return secret; }\n}\nclass B {\n    // of B\n    int f(int a) { return secret; }\n}\n")
        for name, want in (("f", ["class A", "int f(int a)", "2 more of that name, on line 3, 7."]), ("B.f", ["class B", "// of B"])):
            code, out, err = self.tool(f + "::" + name)
            self.assertEqual(code, 0, err)
            self.assertNotIn("secret", out)
            for w in want:
                self.assertIn(w, out)
        self.assertNotIn("more of that name", out)
        self.assertEqual(self.tool(f + "::C.f")[0], 2)

    def test_callers_but_not_what_the_tests_expect(self):
        self.write("shop.py", SHOP)
        self.write("till.py", "from shop import Basket\nprint(Basket('a').total(tax=0))\nsubtotal()\ntotal = 3\n")
        self.write("README.md", "Call `Basket(...).total()` for the sum.\n")
        self.write("till.js", "class Till {\n  total() { return 1; }\n  sum() { return this.total(); }\n}\n")
        self.write("tests/test_shop.py", "def test_total():\n    assert Basket('a').total() == 42\n")
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        code, out, _ = self.tool((self.d / "shop.py").as_posix() + "::Basket.total")
        self.assertEqual(code, 0)
        self.assertIn("Called in:\n  till.py:2: print(Basket('a').total(tax=0))\n  README.md:1: Call `Basket(...).total()` for the sum.\n  till.js:3:", out)
        self.assertIn("Tests that call it: tests/test_shop.py", out)
        self.assertNotIn("42", out)
        self.assertNotIn("subtotal", out)
        self.assertNotIn("README", self.tool((self.d / "shop.py").as_posix() + "::Basket.total", "--callers", "1")[1])

    def test_no_callers_is_not_the_same_as_not_looked(self):
        f, none = self.write("shop.py", SHOP) + "::Basket.total", "Nothing else in the repository calls it."
        for why, there in (("no repository", contextlib.nullcontext()), ("no git", mock.patch.object(subprocess, "run", side_effect=FileNotFoundError("git")))):
            with self.subTest(why), there:
                code, out, _ = self.tool(f)
                self.assertEqual(code, 0)
                self.assertNotIn(none, out)
                self.assertIn("Its callers are unknown", out)
                self.assertIsNone(json.loads(self.tool(f, "--json")[1])[0]["callers"])
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        self.assertIn(none, self.tool(f)[1])
        self.assertEqual(json.loads(self.tool(f, "--json")[1])[0]["callers"], [])
        self.write("tests/test_shop.py", "Basket('a').total()\n")
        out = self.tool(f)[1]
        self.assertNotIn(none, out)
        self.assertIn("Only tests call it: tests/test_shop.py", out)

    def test_callers_where_names_are_not_ascii_and_git_paints(self):
        f = self.write("Jörg Ünit/größe.py", 'def fak(n):\n    """n → n!"""\n    return secret if n < 2 else n * fak(n - 1)\n')
        self.write("Jörg Ünit/zähl.py", "print(fak(3))\n")
        for args in (["init", "-q"], ["config", "color.ui", "always"]):
            subprocess.run(["git", *args], cwd=Path(f).parent, check=True)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
        for mode in ("0", "1"):                                       # 0: Windows gives a program its own code page, not UTF-8
            r = subprocess.run([sys.executable, "-X", "utf8=" + mode, tw.__file__, "spec", f + "::fak"], capture_output=True, env=env)
            self.assertEqual((r.returncode, r.stderr), (0, b""), mode)
            out = r.stdout.decode("utf-8").replace("\r\n", "\n")
            self.assertIn('"""n → n!"""', out)
            self.assertTrue(out.endswith("Called in:\n  zähl.py:1: print(fak(3))\n"), out)
            self.assertNotIn("secret", out)

    def test_callers_in_languages_with_braces(self):
        self.write("A.java", "class A {\n    A(int n) {\n        secret();\n    }\n    int total(int a) {\n        return secret;\n    }\n}\n")
        self.write("B.java", "class B {\n    int total(int a) {\n        return 1;\n    }\n    int all = total(3);\n}\n")
        till = self.write("till.js", "class Till {\n  constructor(n) {\n    secret(n);\n  }\n}\nconst mine = new Till(3);\n")
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        self.assertIn("Called in:\n  B.java:5: int all = total(3);\n", self.tool((self.d / "A.java").as_posix() + "::total")[1] + "\n")
        self.assertIn("Called in:\n  till.js:6: const mine = new Till(3);", self.tool(till + "::Till.constructor")[1])

    def test_wrong_use(self):
        f = self.write("shop.py", SHOP)
        for target, said in ((f, "FILE::NAME"), (f + "::nothing", "no function or class named nothing"), (self.write("a.rb", "def x; end") + "::x", "cannot leave the body out"),
                             ((self.d / "gone.py").as_posix() + "::x", "gone.py")):
            code, _, err = self.tool(target)
            self.assertEqual(code, 2)
            self.assertIn(said, err)


if __name__ == "__main__":
    unittest.main()
