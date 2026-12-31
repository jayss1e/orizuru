/* SPDX-License-Identifier: GPL-3.0-or-later
   Abre el convertidor con el Python que viene en la carpeta.
   Con -DVENTANA hace el programa con ventana, sin eso el de la terminal. */
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>

#define LARGO 32768
static wchar_t aqui[LARGO], orden[LARGO];

static int correr(void)
{
    DWORD n = GetModuleFileNameW(NULL, aqui, LARGO), codigo = 1;
    while (n && aqui[n - 1] != L'\\') n--;
    aqui[n] = 0;

    /* los argumentos tal como llegaron, sin el nombre del programa */
    const wchar_t *a = GetCommandLineW();
    if (*a == L'"') { a++; while (*a && *a != L'"') a++; if (*a) a++; }
    else while (*a && *a != L' ' && *a != L'\t') a++;

#ifdef VENTANA
    const wchar_t *forma = L"\"%ls%ls\" \"%lsapp\\orizuru\" -g%ls", *python = L"python\\pythonw.exe";
#else
    const wchar_t *forma = L"\"%ls%ls\" \"%lsapp\\orizuru\"%ls", *python = L"python\\python.exe";
#endif
    if (wcslen(aqui) * 2 + wcslen(a) + 80 >= LARGO) return 1;
    swprintf(orden, LARGO, forma, aqui, python, aqui, a);

    STARTUPINFOW s = {0};
    PROCESS_INFORMATION p;
    s.cb = sizeof s;
    if (!CreateProcessW(NULL, orden, NULL, NULL, TRUE, 0, NULL, NULL, &s, &p)) {
        BOOL es = PRIMARYLANGID(GetUserDefaultUILanguage()) == LANG_SPANISH;
#ifdef VENTANA
        MessageBoxW(NULL, es ? L"No se encontró la carpeta \"python\". Descomprime el archivo .zip completo antes de abrir el programa."
                             : L"The \"python\" folder was not found. Extract the whole .zip file before opening the program.",
                    L"Orizuru", MB_ICONERROR);
#else
        fwprintf(stderr, es ? L"No se encontro la carpeta \"python\" junto al programa.\n" : L"The \"python\" folder was not found next to the program.\n");
#endif
        return 1;
    }
#ifndef VENTANA
    WaitForSingleObject(p.hProcess, INFINITE);
    GetExitCodeProcess(p.hProcess, &codigo);
#else
    codigo = 0;
#endif
    CloseHandle(p.hThread);
    CloseHandle(p.hProcess);
    return (int)codigo;
}

#ifdef VENTANA
int WINAPI WinMain(HINSTANCE i, HINSTANCE j, LPSTR c, int m) { (void)i; (void)j; (void)c; (void)m; return correr(); }
#else
int main(void) { return correr(); }
#endif
