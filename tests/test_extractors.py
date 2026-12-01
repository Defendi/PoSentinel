"""Testes unitários para extratores determinísticos Python, XML, JS e ModuleScanner."""

from pathlib import Path

import pytest

from posentinel.extractors import (
    JsTermExtractor,
    OdooModuleScanner,
    PythonAstExtractor,
    XmlTermExtractor,
)
from posentinel.models import TermSource


def test_python_ast_extractor_captures_odoo_terms(tmp_path: Path) -> None:
    py_file = tmp_path / "models" / "sale.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text(
        '''"""Docstring ignorada."""
from odoo import _, fields, models
from odoo.tools import LazyTranslate

_lt = LazyTranslate(__name__)


class SaleOrder(models.Model):
    _name = "sale.order"

    name = fields.Char("Order Reference", help="Unique reference")
    note = fields.Text(string="Internal Note")
    partner_id = fields.Many2one("res.partner", "Customer")
    state = fields.Selection([("draft", "Draft"), ("done", "Done")], string="Status")
    code = fields.Integer(string="123")

    def action_confirm(self) -> None:
        msg1 = _("Order confirmed")
        msg2 = _lt("Lazy message")
        msg3 = self.env._("Env translated")
        ignored = f"Dynamic {msg1}"
''',
        encoding="utf-8",
    )

    terms = PythonAstExtractor().extract(py_file, module_name="sale_custom", module_root=tmp_path)
    msgids = [t.msgid for t in terms]

    assert msgids == [
        "Order Reference",
        "Unique reference",
        "Internal Note",
        "Customer",
        "Draft",
        "Done",
        "Status",
        "Order confirmed",
        "Lazy message",
        "Env translated",
    ]
    assert all(t.source == TermSource.PYTHON for t in terms)
    assert all(t.file_path == "models/sale.py" for t in terms)
    assert terms[0].line == 11


def test_xml_extractor_captures_views_actions_menus_and_qweb(tmp_path: Path) -> None:
    xml_file = tmp_path / "views" / "sale_views.xml"
    xml_file.parent.mkdir(parents=True)
    xml_file.write_text(
        """<odoo>
    <menuitem id="menu_root" name="Sales Custom"/>
    <record id="action_sale" model="ir.actions.act_window">
        <field name="name">Custom Orders</field>
        <field name="res_model">sale.order</field>
        <field name="help">Create your first order</field>
    </record>
    <record id="view_sale_form" model="ir.ui.view">
        <field name="name">sale.order.form</field>
        <field name="arch" type="xml">
            <form string="Order Form">
                <button string="Confirm" confirm="Are you sure?"/>
                <field name="note" placeholder="Write a note..."/>
                <div t-translation="off">Technical ID</div>
                <p>Visible QWeb paragraph</p>
                <script>const x = "ignored";</script>
            </form>
        </field>
    </record>
</odoo>
""",
        encoding="utf-8",
    )

    terms = XmlTermExtractor().extract(xml_file, module_name="sale_custom", module_root=tmp_path)
    msgids = [t.msgid for t in terms]

    assert msgids == [
        "Sales Custom",
        "Custom Orders",
        "Create your first order",
        "Order Form",
        "Confirm",
        "Are you sure?",
        "Write a note...",
        "Visible QWeb paragraph",
    ]
    assert "sale.order.form" not in msgids
    assert "Technical ID" not in msgids
    assert 'const x = "ignored";' not in msgids
    assert terms[0].line == 2
    assert terms[0].source == TermSource.XML


def test_xml_extractor_marks_static_xml_as_qweb_owl(tmp_path: Path) -> None:
    owl_file = tmp_path / "static" / "src" / "widget.xml"
    owl_file.parent.mkdir(parents=True)
    owl_file.write_text(
        '<templates><t t-name="CustomWidget"><span title="Tip">Save</span></t></templates>',
        encoding="utf-8",
    )

    terms = XmlTermExtractor().extract(owl_file, module_name="sale_custom", module_root=tmp_path)
    assert [(t.msgid, t.source) for t in terms] == [
        ("Tip", TermSource.QWEB_OWL),
        ("Save", TermSource.QWEB_OWL),
    ]


def test_js_extractor_captures_t_and_lt_ignoring_comments(tmp_path: Path) -> None:
    js_file = tmp_path / "static" / "src" / "app.js"
    js_file.parent.mkdir(parents=True)
    js_file.write_text(
        """// _t("Ignored line comment")
/*
  _t("Ignored block comment")
*/
const a = _t("Save record");
const b = _lt('Loading items...');
const c = _t(`Static template`);
const d = _t(`Dynamic ${value}`);
""",
        encoding="utf-8",
    )

    terms = JsTermExtractor().extract(js_file, module_name="sale_custom", module_root=tmp_path)
    assert [(t.msgid, t.line, t.source) for t in terms] == [
        ("Save record", 5, TermSource.JAVASCRIPT),
        ("Loading items...", 6, TermSource.JAVASCRIPT),
        ("Static template", 7, TermSource.JAVASCRIPT),
    ]


def test_module_scanner_discovers_and_ignores_default_dirs(tmp_path: Path) -> None:
    mod = tmp_path / "my_mod"
    (mod / "models").mkdir(parents=True)
    (mod / "tests").mkdir()
    (mod / "migrations").mkdir()
    (mod / "i18n").mkdir()
    (mod / "__manifest__.py").write_text("{'name': 'My Mod'}", encoding="utf-8")
    (mod / "models" / "a.py").write_text('_("From model")', encoding="utf-8")
    (mod / "tests" / "test_a.py").write_text('_("From test")', encoding="utf-8")
    (mod / "migrations" / "1.0.py").write_text('_("From migration")', encoding="utf-8")
    (mod / "i18n" / "pt_BR.po").write_text('msgid ""\nmsgstr ""\n', encoding="utf-8")

    scanner = OdooModuleScanner()
    modules = scanner.discover_modules(tmp_path, target_lang="pt_BR")
    assert len(modules) == 1
    assert modules[0].name == "my_mod"
    assert modules[0].po_path == mod / "i18n" / "pt_BR.po"

    res_default = scanner.extract_module(modules[0], include_tests=False)
    assert [t.msgid for t in res_default.terms] == ["From model"]

    res_with_tests = scanner.extract_module(modules[0], include_tests=True)
    assert [t.msgid for t in res_with_tests.terms] == ["From model", "From test"]


def test_module_scanner_errors_on_invalid_targets(tmp_path: Path) -> None:
    scanner = OdooModuleScanner()
    with pytest.raises(FileNotFoundError):
        scanner.discover_modules(tmp_path / "nonexistent")

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(ValueError, match="__manifest__.py"):
        scanner.discover_modules(empty_dir)
