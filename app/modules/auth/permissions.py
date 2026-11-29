"""Права ролей. Единственное место, где решается, что можно каждой роли.

                        администратор   менеджер   инженер
  все заказы                  да           да      только назначенные ему
  создание и правка заказа    да           да      только дата завершения и заметка, пока заказ не оплачен
  оплаченный заказ            правка       правка  только чтение (в том числе визиты, материалы, расходы)
  назначение ответственного   да           да      нет
  оплата, доля, удаление      да           нет (удаление только у администратора) / нет
  клиенты, справочники        да           да      нет (выбирает из них в заказе)
  отчёты                      да           да      нет
  настройки заказов и оплаты  да           нет     нет
  пользователи (раздел)      да           нет     нет
  свой пароль, тема           да           да      да
"""
from enum import StrEnum

from app.modules.auth.models import Role


class Permission(StrEnum):
    ORDERS_MANAGE = "orders.manage"  # создать заказ, править основные поля, назначить ответственного, оплата
    ORDERS_DELETE = "orders.delete"
    ORDERS_VIEW_ALL = "orders.view_all"  # без него видны только заказы, где человек ответственный
    CLIENTS = "clients.manage"
    CATALOG = "catalog.manage"
    REPORTS = "reports.view"
    SETTINGS = "settings.manage"
    USERS = "users.manage"  # создание, роли, блокировка, сброс паролей


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission),
    Role.MANAGER: frozenset({Permission.ORDERS_MANAGE, Permission.ORDERS_VIEW_ALL, Permission.CLIENTS,
                             Permission.CATALOG, Permission.REPORTS}),
    Role.ENGINEER: frozenset(),
}


def can(user, permission: Permission | str) -> bool:
    try:
        role = Role(user.role)
    except ValueError:
        return False  # неизвестная роль не получает ничего
    return Permission(permission) in ROLE_PERMISSIONS[role]
