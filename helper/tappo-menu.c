#include <windows.h>
#include "tappo-menu.h"

// Tappo's native_menu_open_settings in each of its languages, which both its menus use.
static const WCHAR *const settings_labels[] = {
	L"Settings", L"设置", L"設定", L"설정", L"Einstellungen", L"Ajustes",
	L"Paramètres", L"Configurações", L"ตั้งค่า",
};

static HMENU added_to;
static BOOL popup_loop;
static BOOL chosen;

static HWND find_helper(void)
{
	return FindWindowExW(HWND_MESSAGE, NULL, MENU_HELPER_CLASS, NULL);
}

static BOOL is_settings(HMENU menu, int position)
{
	WCHAR text[64];
	int i;

	if (!GetMenuStringW(menu, position, text, ARRAYSIZE(text), MF_BYPOSITION)) return FALSE;
	for (i = 0; i < ARRAYSIZE(settings_labels); i++) {
		if (!lstrcmpW(text, settings_labels[i])) return TRUE;
	}
	return FALSE;
}

static BOOL taken(HMENU menu, const WCHAR *label)
{
	WCHAR text[128];

	if (GetMenuState(menu, MENU_ITEM_ID, MF_BYCOMMAND) == (UINT)-1) return FALSE;
	// With the label, it's one a stopped helper left behind for an older build of this library, so it goes.
	if (GetMenuStringW(menu, MENU_ITEM_ID, text, ARRAYSIZE(text), MF_BYCOMMAND) && !lstrcmpW(text, label)) {
		DeleteMenu(menu, MENU_ITEM_ID, MF_BYCOMMAND);
		return FALSE;
	}
	// Should one of Tappo's own items ever have this id, closing the menu would delete that item, so this one stays out instead.
	return TRUE;
}

static void add_item(HMENU menu)
{
	WCHAR label[128];
	HWND helper;
	int count, position;

	if (added_to) return;
	// A window menu opened through TrackPopupMenu is still a window menu, and isn't Tappo's.
	if (GetMenuState(menu, SC_CLOSE, MF_BYCOMMAND) != (UINT)-1) return;
	// The helper's window carries the label, so a menu opened after the bridge stopped stays as Tappo made it.
	if (!(helper = find_helper()) || !InternalGetWindowText(helper, label, ARRAYSIZE(label)) || !label[0]) return;
	if (taken(menu, label) || (count = GetMenuItemCount(menu)) < 1) return;
	// After Tappo's own Settings, or else above its last item, which is Quit in every menu Tappo builds.
	for (position = 0; position < count && !is_settings(menu, position); position++);
	position = position < count ? position + 1 : count - 1;
	if (!InsertMenuW(menu, position, MF_BYPOSITION | MF_STRING, MENU_ITEM_ID, label)) return;
	added_to = menu;
}

static void remove_item(void)
{
	// muda inserts and removes items by position, so the item can't stay in once the menu closes.
	if (added_to && IsMenu(added_to)) DeleteMenu(added_to, MENU_ITEM_ID, MF_BYCOMMAND);
	added_to = NULL;
}

static BOOL highlighted(void)
{
	UINT state = GetMenuState(added_to, MENU_ITEM_ID, MF_BYCOMMAND);

	return state != (UINT)-1 && state & MF_HILITE;
}

static void choose(void)
{
	HWND helper;

	if (chosen) return;
	chosen = TRUE;
	if ((helper = find_helper())) PostMessageW(helper, WM_MENU_CHOSEN, 0, 0);
}

LRESULT CALLBACK tappo_menu_call(int code, WPARAM wparam, LPARAM lparam)
{
	const CWPSTRUCT *call = (const CWPSTRUCT *)lparam;

	if (code == HC_ACTION) {
		switch (call->message) {
		case WM_ENTERMENULOOP:
			// Tappo keeps this library loaded for good, so a helper that stopped with a menu open left the item in it, and the next helper's hook finds it here.
			remove_item();
			popup_loop = call->wParam;
			chosen = FALSE;
			break;
		case WM_INITMENU:
			if (popup_loop) add_item((HMENU)call->wParam);
			break;
		case WM_EXITMENULOOP:
			popup_loop = FALSE;
			remove_item();
			break;
		}
	}
	return CallNextHookEx(NULL, code, wparam, lparam);
}

LRESULT CALLBACK tappo_menu_filter(int code, WPARAM wparam, LPARAM lparam)
{
	const MSG *message = (const MSG *)lparam;
	int position;

	// The pet's menu uses TPM_RETURNCMD, so a chosen item reaches muda as TrackPopupMenu's result and never as a message.
	// Wine's menu loop shows each message to this filter before acting on it, and executes the highlighted item on a button release over it or on Enter.
	if (code == MSGF_MENU && added_to && highlighted()) {
		if (message->message == WM_LBUTTONUP) {
			position = MenuItemFromPoint(NULL, added_to, message->pt);
			if (position >= 0 && GetMenuItemID(added_to, position) == MENU_ITEM_ID) choose();
		} else if (message->message == WM_KEYDOWN && message->wParam == VK_RETURN) {
			choose();
		}
	}
	return CallNextHookEx(NULL, code, wparam, lparam);
}
