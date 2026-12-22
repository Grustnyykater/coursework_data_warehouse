"""Система оценки качества данных хранилища страховой компании."""

from __future__ import annotations

import io
import secrets
import tempfile
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

from ecology_app.config import (
    AUTHOR,
    CONTACT,
    DEFAULT_DARK_DAYS,
    DEFAULT_KWH_PER_GB_YEAR,
    DEFAULT_RUB_PER_GB_YEAR,
    DEMO_USERS,
    DEPARTMENT,
    GROUP,
    ROLES,
    UNIVERSITY,
    WORK_FINISHED,
    WORK_STARTED,
)
from ecology_app.models import AuditLog, BackupRecord, DeleteRequest, RetentionRule, Setting, User, db
from ecology_app.services import (
    apply_retention,
    compressibility,
    copy_source_file,
    ecology_report,
    file_hashes,
    forecast_without_waste,
    manifest_hashes,
    money_and_energy,
    parse_when,
    recommendations,
    restore_backup,
    shift_days,
    utcnow,
    verify_backup,
    write_backup,
)
from ecology_app.store import DocumentStore
from ecology_app.vault import key_from_secret, protect_tree, read_plain

ROOT = Path(__file__).resolve().parents[1]


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(ROOT / "templates"),
        static_folder=str(ROOT / "static"),
    )
    instance = ROOT / "instance"
    instance.mkdir(exist_ok=True)
    app.config.update(
        SECRET_KEY="ecology-coursework-demo",
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{instance / 'ecology.db'}",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        STORAGE=str(instance / "storage"),
        DOCUMENTS=str(instance / "documents.json"),
        BACKUPS=str(instance / "backups"),
        SOURCE=str(ROOT / "data"),
        SEED=True,
        MAX_CONTENT_LENGTH=32 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    Path(app.config["STORAGE"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["BACKUPS"]).mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    app.store = DocumentStore(Path(app.config["DOCUMENTS"]))

    @app.context_processor
    def inject() -> dict:
        return {
            "current_user": _current_user(),
            "roles": ROLES,
            "csrf": _csrf(),
        }

    @app.before_request
    def guard() -> None:
        if request.method == "POST" and request.form.get("csrf") != session.get("csrf"):
            abort(400, "Сессия устарела. Обновите страницу и повторите действие.")
        user = _current_user()
        if user and user.role == "auditor" and request.method == "POST" and request.endpoint != "logout":
            abort(403, "Аудитор может только просматривать данные и выгружать отчёт.")

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException):
        return render_template("error.html", code=error.code, message=error.description), error.code

    @app.errorhandler(Exception)
    def unexpected(error: Exception):
        if isinstance(error, HTTPException):
            return http_error(error)
        app.logger.exception(error)
        return render_template(
            "error.html",
            code=500,
            message="Операция не выполнена. Проверьте введённые значения и доступность каталога данных.",
        ), 500

    _register(app)
    with app.app_context():
        db.create_all()
        if app.config["SEED"]:
            _seed(app)
        _align_created_at(app)
        protect_tree(Path(app.config["STORAGE"]), _vault_key(app))
    return app


def _csrf() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def _current_user() -> User | None:
    username = session.get("username")
    if not username:
        return None
    return User.query.filter_by(username=username).one_or_none()


def _login_required() -> User:
    user = _current_user()
    if user is None:
        abort(401, "Войдите в систему. Неавторизованным функции недоступны.")
    return user


def _role(*roles: str) -> User:
    user = _login_required()
    if user.role not in roles:
        abort(403, "Этой роли действие недоступно.")
    return user


def _audit(username: str, action: str, detail: str) -> None:
    db.session.add(AuditLog(username=username, action=action, detail=detail[:500]))
    db.session.commit()


def _settings() -> dict:
    found = {item.key: item.value for item in Setting.query.all()}
    return {
        "rub": float(found.get("rub_per_gb_year", DEFAULT_RUB_PER_GB_YEAR)),
        "kwh": float(found.get("kwh_per_gb_year", DEFAULT_KWH_PER_GB_YEAR)),
        "dark_days": int(found.get("dark_days", DEFAULT_DARK_DAYS)),
    }


def _set_setting(key: str, value: str) -> None:
    row = db.session.get(Setting, key)
    if row is None:
        db.session.add(Setting(key=key, value=value))
    else:
        row.value = value
    db.session.commit()


def _seed(app: Flask) -> None:
    if User.query.first() is None:
        for username, password, role, full_name in DEMO_USERS:
            user = User(username=username, role=role, full_name=full_name)
            user.set_password(password)
            db.session.add(user)
        db.session.add(Setting(key="rub_per_gb_year", value=str(DEFAULT_RUB_PER_GB_YEAR)))
        db.session.add(Setting(key="kwh_per_gb_year", value=str(DEFAULT_KWH_PER_GB_YEAR)))
        db.session.add(Setting(key="dark_days", value=str(DEFAULT_DARK_DAYS)))
        db.session.commit()
    source = Path(app.config["SOURCE"])
    storage = Path(app.config["STORAGE"])
    if app.store.all_objects():
        return
    if not (source / "clients.csv").exists():
        return
    catalog = {
        "clients.csv": "клиенты",
        "policies.csv": "договоры",
        "claims.csv": "убытки",
        "payments.csv": "платежи",
    }
    for name, category in catalog.items():
        _register_path(app, copy_source_file(source / name, storage, name), name, category, "voronina", None)
    duplicate = copy_source_file(source / "clients.csv", storage, "clients_copy.csv")
    _register_path(app, duplicate, "clients_copy.csv", "клиенты", "voronina", None)
    old = copy_source_file(source / "payments.csv", storage, "payments_archive.csv")
    _register_path(app, old, "payments_archive.csv", "платежи", "voronina", shift_days(utcnow(), 400))


def _register_path(app: Flask, path: Path, name: str, category: str, owner: str, last_access: datetime | None) -> dict:
    sha256, md5 = file_hashes(path)
    moment = datetime.fromtimestamp(path.stat().st_mtime).replace(microsecond=0)
    document = {
        "id": secrets.token_hex(8),
        "name": name,
        "category": category,
        "media_type": "text/csv",
        "size": path.stat().st_size,
        "owner": owner,
        "created_at": moment.isoformat(timespec="seconds"),
        "modified_at": moment.isoformat(timespec="seconds"),
        "last_access": (last_access or moment).isoformat(timespec="seconds"),
        "sha256": sha256,
        "md5": md5,
        "status": "active",
        "stored_name": path.name,
    }
    app.store.insert_object(document)
    return document


def _vault_key(app: Flask) -> bytes:
    return key_from_secret(app.config["SECRET_KEY"])


def _align_created_at(app: Flask) -> None:
    """У архивной копии дата создания не новее даты последнего обращения."""
    for item in app.store.all_objects():
        created = item.get("created_at")
        accessed = item.get("last_access")
        if created and accessed and accessed < created:
            item["created_at"] = accessed
            app.store.replace_object(item["id"], item)


def _apply_rules(app: Flask) -> None:
    rules = [
        {"category": rule.category, "days": rule.days, "action": rule.action}
        for rule in RetentionRule.query.all()
    ]
    changes = apply_retention(app.store.all_objects(), rules)
    for action, item in changes:
        if action == "archive":
            app.store.replace_object(item["id"], item)
            _audit("система", "архив", f"Правило хранения перевело в архив {item['name']}")
        elif action == "delete":
            pending = DeleteRequest.query.filter_by(object_id=item["id"], status="pending").first()
            if pending is None:
                db.session.add(DeleteRequest(
                    object_id=item["id"],
                    object_name=item["name"],
                    requested_by="система",
                ))
                item["status"] = "delete_pending"
                app.store.replace_object(item["id"], item)
                db.session.commit()
                _audit("система", "запрос удаления", f"Правило хранения поставило в очередь {item['name']}")


def _quality(app: Flask) -> dict:
    folder = Path(app.config["STORAGE"])
    required = [folder / f"{name}.csv" for name in ("clients", "policies", "claims", "payments")]
    if not all(path.exists() for path in required):
        objects = [item for item in app.store.all_objects() if item["status"] == "active"]
        if not objects:
            return {"score": 1.0, "release_allowed": True}
        ready = sum(1 for item in objects if item.get("owner") and item.get("category") and item.get("sha256"))
        return {"score": ready / len(objects), "release_allowed": True}
    from insurance_dq.assess import assess_folder

    with tempfile.TemporaryDirectory() as temporary:
        plain = Path(temporary)
        key = _vault_key(app)
        for path in required:
            (plain / path.name).write_bytes(read_plain(path, key))
        assessed = assess_folder(plain)
    if not assessed.get("data_sufficient", True) or assessed.get("dqi") is None:
        return {"score": 0.0, "release_allowed": False}
    return {"score": float(assessed["dqi"]), "release_allowed": bool(assessed["release_allowed"])}


def _report(app: Flask) -> tuple[dict, dict, list[dict]]:
    settings = _settings()
    _apply_rules(app)
    quality = _quality(app)
    rules = [
        {"category": rule.category, "days": rule.days}
        for rule in RetentionRule.query.all()
    ]
    report = ecology_report(
        app.store.all_objects(),
        quality["score"],
        settings["dark_days"],
        retention_rules=rules,
    )
    key = _vault_key(app)
    chunks = []
    storage = Path(app.config["STORAGE"])
    for item in app.store.all_objects():
        if item.get("status") != "active":
            continue
        path = storage / item.get("stored_name", "")
        if path.is_file():
            chunks.append(read_plain(path, key))
    report["compression"] = compressibility(chunks)
    report["release_allowed"] = quality["release_allowed"]
    effect = money_and_energy(report, settings["rub"], settings["kwh"])
    advice = recommendations(report, effect, quality["release_allowed"])
    return report, effect, advice


def _register(app: Flask) -> None:
    @app.get("/")
    def index():
        if _current_user() is None:
            return redirect(url_for("login"))
        return redirect(url_for("dashboard"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = User.query.filter_by(username=request.form.get("username", "").strip()).one_or_none()
            password = request.form.get("password", "")
            if user is None or not user.check_password(password):
                flash("Неверное имя или пароль.", "error")
            else:
                session["username"] = user.username
                session["csrf"] = secrets.token_hex(16)
                _audit(user.username, "вход", "Успешная авторизация")
                return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        username = session.get("username")
        session.clear()
        if username:
            _audit(username, "выход", "Завершение сессии")
        return redirect(url_for("login"))

    @app.get("/about")
    def about():
        return render_template(
            "about.html",
            author=AUTHOR,
            group=GROUP,
            university=UNIVERSITY,
            department=DEPARTMENT,
            contact=CONTACT,
            started=WORK_STARTED.strftime("%d.%m.%Y"),
            finished=WORK_FINISHED.strftime("%d.%m.%Y"),
        )

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            full_name = request.form.get("full_name", "").strip()
            if len(username) < 3 or len(password) < 4 or not full_name:
                flash("Нужны имя не короче 3 символов, пароль не короче 4 и ФИО.", "error")
            elif User.query.filter_by(username=username).first():
                flash("Такое имя уже занято.", "error")
            else:
                user = User(username=username, role="owner", full_name=full_name)
                user.set_password(password)
                db.session.add(user)
                db.session.commit()
                _audit(username, "регистрация", "Новый владелец данных")
                flash("Учётная запись создана. Войдите.", "ok")
                return redirect(url_for("login"))
        return render_template("register.html")

    @app.get("/dashboard")
    def dashboard():
        _login_required()
        report, effect, advice = _report(app)
        history = app.store.snapshots_all()[-12:]
        return render_template(
            "dashboard.html",
            report=report,
            effect=effect,
            advice=advice,
            forecast=forecast_without_waste(report),
            history=history,
            users=User.query.count(),
        )

    @app.post("/dashboard/calculate")
    def calculate():
        user = _login_required()
        report, _effect, _advice = _report(app)
        app.store.add_snapshot({
            "at": utcnow().isoformat(timespec="seconds"),
            "index": report["index"],
            "total_bytes": report["total_bytes"],
            "scores": report["scores"],
        })
        _audit(user.username, "расчёт", f"Индекс {report['index'] * 100:.2f} %")
        flash("Снимок индекса записан в историю.", "ok")
        return redirect(url_for("dashboard"))

    @app.route("/objects", methods=["GET", "POST"])
    def objects():
        user = _login_required()
        if request.method == "POST":
            _role("owner", "steward", "admin")
            upload = request.files.get("file")
            name = request.form.get("name", "").strip()
            category = request.form.get("category", "").strip() or "прочее"
            if upload is None or not upload.filename:
                flash("Выберите файл выгрузки.", "error")
                return redirect(url_for("objects"))
            safe = Path(upload.filename).name
            if not name:
                name = safe
            target = Path(app.config["STORAGE"]) / f"{secrets.token_hex(4)}_{safe}"
            upload.save(target)
            document = _register_path(app, target, name, category, user.username, None)
            _audit(user.username, "создание", f"Зарегистрирован объект {document['name']}")
            flash("Объект добавлен в каталог.", "ok")
            return redirect(url_for("objects"))
        query = request.args.get("q", "").strip().lower()
        sort = request.args.get("sort", "name")
        rows = [item for item in app.store.all_objects() if item["status"] != "deleted"]
        if query:
            rows = [
                item for item in rows
                if query in " ".join((
                    item["name"],
                    item.get("category") or "",
                    item.get("owner") or "",
                    item.get("media_type") or "",
                    str(item.get("size") or ""),
                    item.get("last_access") or "",
                )).lower()
            ]
        if sort == "size":
            rows.sort(key=lambda item: int(item["size"]), reverse=True)
        elif sort == "access":
            rows.sort(key=lambda item: item["last_access"])
        elif sort == "toxicity":
            report, _effect, _advice = _report(app)
            dark_ids = {item["id"] for item in report["dark"]}
            extra_ids = {item["id"] for group in report["duplicate_groups"] for item in group[1:]}
            rows.sort(
                key=lambda item: (item["id"] in extra_ids or item["id"] in dark_ids, int(item["size"])),
                reverse=True,
            )
        else:
            rows.sort(key=lambda item: item["name"].lower())
        return render_template("objects.html", rows=rows, query=query, sort=sort)

    @app.route("/objects/<object_id>", methods=["GET", "POST"])
    def object_detail(object_id: str):
        user = _login_required()
        document = app.store.get_object(object_id)
        if document is None:
            abort(404, "Объект не найден.")
        if request.method == "POST":
            _role("owner", "steward", "admin")
            if user.role == "owner" and document["owner"] != user.username:
                abort(403, "Владелец может менять только свои объекты.")
            action = request.form.get("action")
            if action == "save":
                document["category"] = request.form.get("category", document["category"]).strip() or document["category"]
                document["owner"] = request.form.get("owner", document["owner"]).strip() or document["owner"]
                access = request.form.get("last_access", "").strip()
                if access:
                    try:
                        parse_when(access)
                    except ValueError:
                        flash("Дата обращения должна быть в виде ГГГГ-ММ-ДД.", "error")
                        return redirect(url_for("object_detail", object_id=object_id))
                    document["last_access"] = f"{access}T00:00:00"
                app.store.replace_object(object_id, document)
                _audit(user.username, "изменение", f"Обновлены метаданные {document['name']}")
                flash("Метаданные сохранены.", "ok")
            elif action == "request_archive":
                document["status"] = "archive_pending"
                app.store.replace_object(object_id, document)
                _audit(user.username, "запрос архива", document["name"])
                flash("Запрос на архивирование передан дата-стюарду.", "ok")
            elif action == "request_delete":
                db.session.add(DeleteRequest(
                    object_id=object_id,
                    object_name=document["name"],
                    requested_by=user.username,
                ))
                document["status"] = "delete_pending"
                app.store.replace_object(object_id, document)
                db.session.commit()
                _audit(user.username, "запрос удаления", document["name"])
                flash("Запрос на удаление передан администратору.", "ok")
            return redirect(url_for("object_detail", object_id=object_id))
        rows = _preview(
            Path(app.config["STORAGE"]) / document["stored_name"],
            request.args.get("q", ""),
            request.args.get("column", ""),
            _vault_key(app),
        )
        return render_template("object_detail.html", document=document, preview=rows)

    @app.post("/requests/<int:request_id>/confirm")
    def confirm_delete(request_id: int):
        user = _role("admin")
        ticket = db.session.get(DeleteRequest, request_id)
        if ticket is None or ticket.status != "pending":
            abort(404, "Запрос не найден.")
        document = app.store.get_object(ticket.object_id)
        if document is not None:
            path = Path(app.config["STORAGE"]) / document["stored_name"]
            if path.exists():
                path.unlink()
            document["status"] = "deleted"
            document["size"] = 0
            app.store.replace_object(document["id"], document)
        ticket.status = "done"
        db.session.commit()
        _audit(user.username, "удаление", f"Подтверждено удаление {ticket.object_name}")
        flash("Объект удалён и записан в журнал.", "ok")
        return redirect(url_for("retention"))

    @app.route("/retention", methods=["GET", "POST"])
    def retention():
        user = _login_required()
        if request.method == "POST":
            _role("steward", "admin")
            category = request.form.get("category", "").strip()
            try:
                days = int(request.form.get("days", ""))
            except ValueError:
                flash("Срок хранения должен быть целым числом суток.", "error")
                return redirect(url_for("retention"))
            action = request.form.get("rule_action", "archive")
            if not category or days < 1 or action not in ("archive", "delete"):
                flash("Укажите категорию, положительный срок и действие.", "error")
                return redirect(url_for("retention"))
            db.session.add(RetentionRule(category=category, days=days, action=action))
            db.session.commit()
            _audit(user.username, "правило хранения", f"{category}: {days} суток, {action}")
            flash("Правило хранения сохранено.", "ok")
            return redirect(url_for("retention"))
        report, _effect, _advice = _report(app)
        return render_template(
            "retention.html",
            rules=RetentionRule.query.order_by(RetentionRule.category).all(),
            requests=DeleteRequest.query.filter_by(status="pending").all(),
            dark=report["dark"],
            duplicates=report["duplicate_groups"],
            pending_archive=[item for item in app.store.all_objects() if item.get("status") == "archive_pending"],
        )

    @app.post("/duplicates/confirm")
    def confirm_duplicate():
        user = _role("steward", "admin")
        digest = request.form.get("sha256", "").strip()
        if len(digest) < 16:
            abort(400, "Не указана контрольная сумма дубликата.")
        _audit(user.username, "подтверждение дубликата", digest[:16])
        flash("Дубликат подтверждён. Запись есть в журнале, файлы не изменены.", "ok")
        return redirect(url_for("retention"))

    @app.post("/objects/<object_id>/archive")
    def archive(object_id: str):
        user = _role("steward", "admin")
        document = app.store.get_object(object_id)
        if document is None:
            abort(404, "Объект не найден.")
        document["status"] = "archived"
        app.store.replace_object(object_id, document)
        _audit(user.username, "архив", document["name"])
        flash("Объект переведён в архив и больше не входит в активный объём.", "ok")
        return redirect(url_for("retention"))

    @app.route("/backups", methods=["GET", "POST"])
    def backups():
        user = _login_required()
        if request.method == "POST":
            _role("admin")
            kind = request.form.get("kind", "full")
            if kind not in ("full", "incremental"):
                abort(400, "Неизвестный вид копии.")
            previous = BackupRecord.query.filter_by(kind="full").order_by(BackupRecord.id.desc()).first()
            since = None
            if kind == "incremental":
                if previous is None:
                    flash("Сначала создайте полную копию.", "error")
                    return redirect(url_for("backups"))
                since = manifest_hashes(Path(app.config["BACKUPS"]) / previous.filename)
            filename = f"{kind}-{utcnow().strftime('%Y%m%d%H%M%S')}.zip"
            path = Path(app.config["BACKUPS"]) / filename
            try:
                meta = write_backup(kind, Path(app.config["STORAGE"]), Path(app.config["DOCUMENTS"]), path, since)
            except OSError:
                flash("Не удалось записать копию. Проверьте каталог резервных копий.", "error")
                return redirect(url_for("backups"))
            verified = verify_backup(path, meta["sha256"])
            db.session.add(BackupRecord(
                kind=kind,
                filename=filename,
                sha256=meta["sha256"],
                file_count=meta["file_count"],
                verified=verified,
            ))
            db.session.commit()
            _audit(user.username, "резервная копия", f"{kind}, файлов {meta['file_count']}, сверка {'успешна' if verified else 'не сошлась'}")
            flash("Копия создана, контрольная сумма проверена." if verified else "Копия записана, но сумма не сошлась.", "ok" if verified else "error")
            return redirect(url_for("backups"))
        return render_template("backups.html", copies=BackupRecord.query.order_by(BackupRecord.id.desc()).all())

    @app.post("/backups/<int:backup_id>/restore")
    def restore(backup_id: int):
        user = _role("admin")
        copy = db.session.get(BackupRecord, backup_id)
        if copy is None:
            abort(404, "Копия не найдена.")
        path = Path(app.config["BACKUPS"]) / copy.filename
        if not verify_backup(path, copy.sha256):
            flash("Контрольная сумма копии не сошлась. Восстановление остановлено.", "error")
            return redirect(url_for("backups"))
        try:
            count = restore_backup(path, Path(app.config["STORAGE"]), Path(app.config["DOCUMENTS"]))
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("backups"))
        app.store.close()
        app.store = DocumentStore(Path(app.config["DOCUMENTS"]))
        _audit(user.username, "восстановление", f"{copy.filename}, файлов {count}")
        flash(f"Восстановлено файлов: {count}. Контрольные суммы манифеста сошлись.", "ok")
        return redirect(url_for("backups"))

    @app.route("/users", methods=["GET", "POST"])
    def users():
        user = _role("admin")
        if request.method == "POST":
            target = db.session.get(User, int(request.form.get("user_id", "0") or 0))
            role = request.form.get("role", "")
            if target is None or role not in ROLES:
                flash("Выберите пользователя и допустимую роль.", "error")
                return redirect(url_for("users"))
            if target.username == user.username and role != "admin":
                flash("Нельзя снять с себя роль администратора.", "error")
                return redirect(url_for("users"))
            target.role = role
            db.session.commit()
            _audit(user.username, "роль", f"{target.username} -> {role}")
            flash("Роль обновлена.", "ok")
            return redirect(url_for("users"))
        return render_template("users.html", accounts=User.query.order_by(User.username).all())

    @app.route("/settings", methods=["GET", "POST"])
    def settings():
        user = _role("admin")
        if request.method == "POST":
            try:
                rub = float(request.form.get("rub", "").replace(",", "."))
                kwh = float(request.form.get("kwh", "").replace(",", "."))
                days = int(request.form.get("dark_days", ""))
            except ValueError:
                flash("Удельные показатели должны быть числами, срок — целым.", "error")
                return redirect(url_for("settings"))
            if rub < 0 or kwh < 0 or days < 1:
                flash("Стоимость и энергия не бывают отрицательными, срок тёмных данных — не меньше суток.", "error")
                return redirect(url_for("settings"))
            _set_setting("rub_per_gb_year", str(rub))
            _set_setting("kwh_per_gb_year", str(kwh))
            _set_setting("dark_days", str(days))
            _audit(user.username, "настройки", f"руб/ГБ {rub}, кВт·ч/ГБ {kwh}, тёмные данные {days} суток")
            flash("Удельные показатели сохранены.", "ok")
            return redirect(url_for("settings"))
        return render_template("settings.html", settings=_settings())

    @app.get("/audit")
    def audit():
        _role("auditor", "admin")
        return render_template("audit.html", rows=AuditLog.query.order_by(AuditLog.id.desc()).limit(200).all())

    @app.get("/report.txt")
    def report_text():
        _role("auditor", "admin", "steward")
        report, effect, advice = _report(app)
        lines = [
            "ОТЧЁТ ОБ ЭКОЛОГИЧНОСТИ ДАННЫХ",
            f"Индекс: {report['index'] * 100:.2f} %",
            f"Прогноз после снятия избыточности: {forecast_without_waste(report) * 100:.2f} %",
            f"Объём, байт: {report['total_bytes']}",
            f"Лишние копии, байт: {report['extra_bytes']}",
            f"Тёмные данные, байт: {report['dark_bytes']}",
            f"Средний возраст, сутки: {report['mean_age_days']:.1f}",
            f"Максимальный возраст, сутки: {report['max_age_days']}",
            f"Сжимаемость, доля снятого объёма: {report['compression']['saved_share']:.4f}",
            f"Сверх срока хранения, байт: {report['overdue_bytes']}",
            f"Групп версий: {len(report['version_groups'])}",
            f"Стоимость хранения, руб/год: {effect['total_cost']:.2f}",
            f"Из них на избыточные данные: {effect['waste_cost']:.2f}",
            f"Энергия, кВт·ч/год: {effect['total_kwh']:.4f}",
            f"Из них на избыточные данные: {effect['waste_kwh']:.4f}",
            "",
            "Рекомендации:",
        ]
        for item in advice:
            lines.append(f"- {item['title']}. {item['text']}")
        return "\n".join(lines) + "\n", 200, {"Content-Type": "text/plain; charset=utf-8"}


def _preview(path: Path, query: str, column: str, key: bytes) -> dict:
    if not path.exists() or path.suffix.lower() != ".csv":
        return {"headers": [], "rows": [], "note": "Для этого объекта табличный просмотр недоступен."}
    import csv
    text = read_plain(path, key).decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames or []
    rows = []
    needle = query.strip().lower()
    for record in reader:
        if needle and not any(needle in str(value).lower() for value in record.values()):
            continue
        rows.append(record)
        if len(rows) >= 50:
            break
    if column in headers:
        rows.sort(key=lambda record: record.get(column, ""))
    return {"headers": headers, "rows": rows, "note": "Показаны первые 50 подходящих строк."}
