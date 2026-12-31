// SPDX-License-Identifier: GPL-3.0-or-later
// Lee un .opj con liborigin y lo escribe como JSON por la salida estándar.
#include "OriginFile.h"
#include <charconv>
#include <cmath>
#include <cstdio>
#include <iostream>
using namespace std;

static string txt(const string& s) {
	string r = "\"";
	for (unsigned char c : s) {
		if (c == '"' || c == '\\') { r += '\\'; r += c; }
		else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); r += b; }
		else r += c;
	}
	return r + "\"";
}
// Si el dato se guardó en precisión simple, escribe sus cifras reales (0.134919 y no 0.13491900265).
static string num(double v) {
	if (v == _ONAN || !isfinite(v)) return "null";
	char b[64];
	float f = (float)v;
	auto r = ((double)f == v) ? to_chars(b, b + 64, f) : to_chars(b, b + 64, v);
	return string(b, r.ptr);
}
// Los registros tal como vienen, que leer_opju.py entiende igual que los del .opju.
static string hex(const string& s) {
	static const char* d = "0123456789abcdef";
	string r = "\"";
	for (unsigned char c : s) { r += d[c >> 4]; r += d[c & 15]; }
	return r + "\"";
}
static bool aparte(const Origin::GraphCurve& c) {
	auto propio = [](const Origin::Color& q) { return q.type == Origin::Color::Indexing || q.type == Origin::Color::Mapping; };
	return c.rawData.size() < (1 << 20) && (c.fillArea || propio(c.symbolColor) || propio(c.fillAreaColor));
}
static string color(const Origin::Color& c) {
	string r = "{\"tipo\":" + to_string((int)c.type) + ",\"regular\":" + to_string((int)c.regular);
	if (c.type == Origin::Color::Custom || c.type == Origin::Color::RGB)
		r += ",\"rgb\":[" + to_string(c.custom[0]) + "," + to_string(c.custom[1]) + "," + to_string(c.custom[2]) + "]";
	return r + "}";
}
static void columnas(const vector<Origin::SpreadColumn>& cs) {
	cout << "\"columnas\":[";
	for (size_t j = 0; j < cs.size(); j++) {
		const auto& c = cs[j];
		cout << (j ? ",\n" : "\n") << "{\"nombre\":" << txt(c.name) << ",\"dataset\":" << txt(c.dataset_name)
		     << ",\"tipo\":" << (int)c.type << ",\"valor\":" << (int)c.valueType << ",\"formato\":" << c.valueTypeSpecification << ",\"hoja\":" << c.sheet
		     << ",\"largo\":" << txt(c.longName) << ",\"unidad\":" << txt(c.units) << ",\"comentario\":" << txt(c.comment) << ",\"formula\":" << txt(c.command) << ",\"datos\":[";
		for (size_t i = 0; i < c.data.size(); i++) {
			if (i) cout << ",";
			if (c.data[i].type() == Origin::variant::V_DOUBLE) cout << num(c.data[i].as_double());
			else cout << txt(c.data[i].as_string());
		}
		cout << "]}";
	}
	cout << "]";
}
static string rect(const Origin::Rect& r) {
	return "[" + to_string(r.left) + "," + to_string(r.top) + "," + to_string(r.right) + "," + to_string(r.bottom) + "]";
}
static string visible(const Origin::TextBox& t) { return t.shown ? t.text : ""; }
static void eje(const char* n, const Origin::GraphAxis& a) {
	cout << "\"" << n << "\":{\"min\":" << num(a.min) << ",\"max\":" << num(a.max) << ",\"escala\":" << (int)a.scale
	     << ",\"paso\":" << num(a.step) << ",\"etiquetas\":[" << (a.tickAxis[0].showMajorLabels ? "true" : "false") << "," << (a.tickAxis[1].showMajorLabels ? "true" : "false")
	     << "],\"factor\":" << txt(a.formatAxis[0].factor) << ",\"titulo\":" << txt(visible(a.formatAxis[0].label.text.empty() || !a.formatAxis[0].label.shown ? a.formatAxis[1].label : a.formatAxis[0].label)) << "}";
}
int main(int argc, char** argv) {
	if (argc != 2) { cerr << "uso: leer_opj archivo.opj\n"; return 2; }
	OriginFile o(argv[1]);
	try {
		if (!o.parse()) { cerr << "liborigin no pudo leer el archivo\n"; return 1; }
	} catch (const exception& e) { cerr << "liborigin falló: " << e.what() << "\n"; return 1; }
	cout << "{\"version\":" << o.version() << ",\"libros\":[";
	bool p = true;
	for (size_t s = 0; s < o.spreadCount(); s++) {
		auto& h = o.spread(s);
		cout << (p ? "" : ",") << "{\"nombre\":" << txt(h.name) << ",\"etiqueta\":" << txt(h.label) << ",\"hojas\":[{\"nombre\":\"\",";
		p = false; columnas(h.columns); cout << "}]}";
	}
	for (size_t e = 0; e < o.excelCount(); e++) {
		auto& x = o.excel(e);
		cout << (p ? "" : ",") << "{\"nombre\":" << txt(x.name) << ",\"etiqueta\":" << txt(x.label) << ",\"hojas\":[";
		p = false;
		for (size_t s = 0; s < x.sheets.size(); s++) {
			cout << (s ? "," : "") << "{\"nombre\":" << txt(x.sheets[s].name.empty() ? "Hoja" + to_string(s + 1) : x.sheets[s].name) << ",";
			columnas(x.sheets[s].columns); cout << "}";
		}
		cout << "]}";
	}
	cout << "],\"matrices\":["; p = true;
	for (size_t m = 0; m < o.matrixCount(); m++)
		for (auto& h : o.matrix(m).sheets) {
			cout << (p ? "" : ",") << "{\"nombre\":" << txt(o.matrix(m).name) << ",\"hoja\":" << txt(h.name)
			     << ",\"filas\":" << h.rowCount << ",\"cols\":" << h.columnCount;
			if (h.coordinates.size() == 4) cout << ",\"rango\":{\"y2\":" << num(h.coordinates[0]) << ",\"x2\":" << num(h.coordinates[1]) << ",\"y1\":" << num(h.coordinates[2]) << ",\"x1\":" << num(h.coordinates[3]) << "}";
			cout << ",\"datos\":[";
			p = false;
			for (size_t i = 0; i < h.data.size(); i++) cout << (i ? "," : "") << num(h.data[i]);
			cout << "]}";
		}
	cout << "],\"funciones\":[";
	for (size_t f = 0; f < o.functionCount(); f++) {
		auto& u = o.function(f);
		cout << (f ? "," : "") << "{\"nombre\":" << txt(u.name) << ",\"formula\":" << txt(u.formula) << ",\"desde\":" << num(u.begin) << ",\"hasta\":" << num(u.end) << "}";
	}
	cout << "],\"notas\":[";
	for (size_t n = 0; n < o.noteCount(); n++)
		cout << (n ? "," : "") << "{\"nombre\":" << txt(o.note(n).name) << ",\"texto\":" << txt(o.note(n).text) << "}";
	cout << "],\"graficas\":[";
	for (size_t g = 0; g < o.graphCount(); g++) {
		auto& G = o.graph(g);
		cout << (g ? "," : "") << "\n{\"nombre\":" << txt(G.name) << ",\"etiqueta\":" << txt(G.label) << ",\"ancho\":" << G.width << ",\"alto\":" << G.height << ",\"es3d\":" << (G.is3D ? "true" : "false") << ",\"capas\":[";
		for (size_t l = 0; l < G.layers.size(); l++) {
			auto& L = G.layers[l];
			cout << (l ? "," : "") << "{"; eje("x", L.xAxis); cout << ","; eje("y", L.yAxis);
			cout << ",\"rect\":" << rect(L.clientRect) << ",\"rect_leyenda\":" << rect(L.legend.clientRect)
			     << ",\"cascada\":" << (L.isWaterfall ? "true" : "false") << ",\"desfase\":[" << L.xOffset << "," << L.yOffset << "]"<< ",\"hist\":[" << num(L.histogramBin) << "," << num(L.histogramBegin) << "," << num(L.histogramEnd) << "]"
			     << ",\"leyenda\":" << txt(L.legend.text) << ",\"textos\":[";
			for (size_t t = 0; t < L.texts.size(); t++) cout << (t ? "," : "") << "{\"texto\":" << txt(L.texts[t].text) << ",\"rect\":" << rect(L.texts[t].clientRect)
				     << ",\"tam\":" << L.texts[t].fontSize << ",\"giro\":" << L.texts[t].rotation << ",\"color\":" << color(L.texts[t].color) << "}";
			cout << "],\"crudo\":" << hex(L.raw) << ",\"caja_cruda\":" << hex(L.rawBox) << ",\"barra_cruda\":" << hex(L.rawScale) << ",\"cortes_crudos\":[";
			for (size_t t = 0; t < L.rawBreaks.size(); t++) cout << (t ? "," : "") << hex(L.rawBreaks[t]);
			cout << "],\"figuras_crudas\":[";
			for (size_t t = 0; t < L.rawShapes.size(); t++) cout << (t ? "," : "") << "[" << hex(L.rawShapes[t].first) << "," << hex(L.rawShapes[t].second) << "]";
			cout << "],\"curvas\":[";
			for (size_t c = 0; c < L.curves.size(); c++) {
				auto& C = L.curves[c];
				cout << (c ? "," : "") << "{\"tipo\":" << (int)C.type << ",\"oculta\":" << (C.hidden ? "true" : "false")
				     << ",\"datos\":" << txt(C.dataName) << ",\"datos_x\":" << txt(C.xDataName) << ",\"x\":" << txt(C.xColumnName) << ",\"y\":" << txt(C.yColumnName)
				     << ",\"estilo\":" << (int)C.lineStyle << ",\"grosor\":" << num(C.lineWidth) << ",\"color\":" << color(C.lineColor)
				     << ",\"color_simbolo\":" << color(C.symbolColor) << ",\"relleno\":" << color(C.fillAreaColor) << ",\"area\":" << (C.fillArea ? "true" : "false")
				     << ",\"tipo_area\":" << (int)C.fillAreaType << ",\"borde\":" << color(C.fillAreaPatternBorderColor) << ",\"grosor_borde\":" << num(C.fillAreaPatternBorderWidth)
				     << ",\"interior\":" << (int)C.symbolInterior << ",\"simbolo\":" << (int)C.symbolShape << ",\"tam\":" << num(C.symbolSize) << ",\"crudo\":" << hex(C.raw);
				if (aparte(C)) cout << ",\"aparte\":" << hex(C.rawData);
				if (C.type == Origin::GraphCurve::Contour || C.type == Origin::GraphCurve::XYZContour) {
					cout << ",\"z\":" << txt(C.zColumnName) << ",\"niveles\":[";
					auto& v = C.colorMap.levels;
					for (size_t i = 0; i < v.size(); i++)
						cout << (i ? "," : "") << "[" << num(v[i].first) << "," << color(v[i].second.fillColor) << "," << (v[i].second.lineVisible ? "true" : "false")
						     << "," << (v[i].second.labelVisible ? "true" : "false") << "," << color(v[i].second.lineColor) << "," << num(v[i].second.lineWidth) << "]";
					cout << "]";
				}
				cout << "}";
			}
			cout << "]}";
		}
		cout << "]}";
	}
	cout << "],\"mascaras\":[";
	auto& mr = o.maskedRows();
	for (size_t m = 0; m < mr.size(); m++) {
		cout << (m ? "," : "") << "[" << txt(mr[m].first) << ",[";
		for (size_t i = 0; i < mr[m].second.size(); i++) cout << (i ? "," : "") << mr[m].second[i];
		cout << "]]";
	}
	cout << "],\"registro\":" << txt(o.resultsLogString()) << "}\n";
}
