import os
import struct
import threading
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.font import Font

# ----------------------------
# Parámetros del proyecto
# ----------------------------
TAMANO_DISQUETE = 1440 * 1024
TAMANO_SECTOR = 512
TAMANO_CLUSTER_DEFECTO = 1024  
TAMANO_ENTRADA = 64
SUPERBLOQUE_CLUSTER = 0

CLUSTERS_DIRECTORIO_DEFECTO = 4 
NOMBRE_SISTEMA_ARCHIVOS = 'FiUnamFS'
VERSION_SISTEMA = '26-1'  
ARCHIVO_IMAGEN = 'fiunamfs.img'

archivo_mutex = threading.Lock() 

FILE_MARK = b'\x2d'             
EMPTY_MARK = b'\x2f'            
EMPTY_NAME_MARKER = b'.' * 14 

# -----------------------------------------------------
# Clase principal del sistema de archivos
# -----------------------------------------------------

class SistemaArchivosFiUnamFS:

    def __init__(self, imagen_archivo=ARCHIVO_IMAGEN):
        self.imagen_archivo = imagen_archivo
        self.tamano_cluster = TAMANO_CLUSTER_DEFECTO
        self.clusters_directorio = CLUSTERS_DIRECTORIO_DEFECTO
        self.total_clusters = None
        self.etiqueta_volumen = None

    def verificar_existencia_imagen(self):
        """ Verifica si el archivo .img existe """
        return os.path.exists(self.imagen_archivo)

    def leer_superbloque(self):
        """
        Lee y valida superbloque. Actualiza configuración del FS.
        Usa Locks para asegurar lectura atómica si hubiera hilos concurrentes leyendo.
        """
        with archivo_mutex:
            with open(self.imagen_archivo, 'rb') as img:
                img.seek(0)
                superbloque = img.read(1024)
                
                # Validaciones de texto (Nombre y Versión)
                nombre = superbloque[0:8].decode('ascii', errors='ignore').rstrip('\x00').strip()
                version = superbloque[10:15].decode('ascii', errors='ignore').rstrip('\x00').strip()
                self.etiqueta_volumen = superbloque[20:36].decode('ascii', errors='ignore').rstrip('\x00').strip()

                if nombre != NOMBRE_SISTEMA_ARCHIVOS:
                    raise ValueError(f"Sistema de archivos desconocido: {nombre}")

                if version != VERSION_SISTEMA:
                    raise ValueError(f"Versión incompatible: {version}. Se esperaba {VERSION_SISTEMA}")

                # Lectura de enteros little-endian (<I)
                try:
                    self.tamano_cluster = struct.unpack('<I', superbloque[40:44])[0]
                    self.clusters_directorio = struct.unpack('<I', superbloque[45:49])[0]
                    self.total_clusters = struct.unpack('<I', superbloque[50:54])[0]
                except Exception:
                    pass

                # Si total_clusters es 0 o erróneo, calcularlo
                if self.total_clusters == 0:
                    img.seek(0, os.SEEK_END)
                    tam_img = img.tell()
                    self.total_clusters = tam_img // self.tamano_cluster

    def leer_entradas_directorio(self):
        """ Retorna una lista de diccionarios con la metadata de los archivos activos """
        directorio = []
        
        with archivo_mutex:
            with open(self.imagen_archivo, 'rb') as img:
                tam_cluster = self.tamano_cluster
                # Recorremos los clusters dedicados al directorio
                for cluster in range(self.clusters_directorio):
                    posicion_inicial = (SUPERBLOQUE_CLUSTER + 1 + cluster) * tam_cluster
                    img.seek(posicion_inicial)
                    cluster_datos = img.read(tam_cluster)

                    # Recorremos cada entrada de 64 bytes dentro del cluster
                    for offset in range(0, tam_cluster, TAMANO_ENTRADA):
                        entrada_bytes = cluster_datos[offset:offset + TAMANO_ENTRADA]
                        
                        # Byte 0: Tipo de archivo o vacio
                        tipo = entrada_bytes[0:1]
                        
                        # Si es marca de vacío, saltar
                        if tipo == EMPTY_MARK:
                            continue
                        
                        # Parsear nombre
                        nombre_raw = entrada_bytes[1:15]

                        if nombre_raw == EMPTY_NAME_MARKER:
                            continue

                        nombre = nombre_raw.decode('ascii', errors='ignore').rstrip('\x00').strip()

                        # DESCARTAR basura común
                        if nombre == "" or nombre.replace("-", "") == "":
                            continue
                        
                        # Parsear enteros
                        cluster_ini = struct.unpack('<I', entrada_bytes[16:20])[0]
                        tamano = struct.unpack('<I', entrada_bytes[20:24])[0]
                        
                        # Parsear fechas
                        creacion = entrada_bytes[24:38].decode('ascii', errors='ignore')
                        modif = entrada_bytes[38:52].decode('ascii', errors='ignore')

                        try:
                            tipo_char = tipo.decode('ascii')
                        except:
                            tipo_char = '?'

                        directorio.append({
                            'raw_tipo': tipo,
                            'tipo_show': tipo_char,
                            'Nombre': nombre,
                            'Tamaño': tamano,
                            'Cluster Inicial': cluster_ini,
                            'Fecha Creación': creacion,
                            'Fecha Modificación': modif
                        })
        return directorio

    def _obtener_mapa_clusters(self):
        """ Mapa booleano de clusters ocupados """
        ocupados = [False] * self.total_clusters
        
        # Superbloque ocupado
        ocupados[0] = True
        
        # Clusters de directorio ocupados
        for i in range(1, 1 + self.clusters_directorio):
            if i < self.total_clusters:
                ocupados[i] = True

        # Clusters de archivos ocupados
        entradas = self.leer_entradas_directorio()
        for archivo in entradas:
            inicio = archivo['Cluster Inicial']
            if archivo['Tamaño'] > 0:
                num_clusters = (archivo['Tamaño'] + self.tamano_cluster - 1) // self.tamano_cluster
            else:
                num_clusters = 0
            
            for offset in range(num_clusters):
                idx = inicio + offset
                if idx < self.total_clusters:
                    ocupados[idx] = True
        return ocupados


# -----------------------------------------------------
# Lógica
# -----------------------------------------------------

class OperacionesFS:
    def __init__(self, sistema: SistemaArchivosFiUnamFS):
        self.fs = sistema

    def listar(self):
        self.fs.leer_superbloque()
        return self.fs.leer_entradas_directorio()

    def copiar_a_pc(self, nombre_fiunam, destino=None):
        """ Copia un archivo del FS virtual a tu computadora """
        try:
            self.fs.leer_superbloque()
            archivos = self.fs.leer_entradas_directorio()
            archivo_obj = next((a for a in archivos if a['Nombre'] == nombre_fiunam), None)

            if not archivo_obj:
                return False, f"El archivo '{nombre_fiunam}' no existe en FiUnamFS."

            # Definir ruta destino local
            if destino is None:
                destino = os.getcwd()
            
            ruta_local = os.path.join(destino, nombre_fiunam)
            
            # Evitar sobreescritura
            if os.path.exists(ruta_local):
                base, ext = os.path.splitext(nombre_fiunam)
                contador = 1
                while os.path.exists(ruta_local):
                    ruta_local = os.path.join(destino, f"{base}({contador}){ext}")
                    contador += 1

            # Leer datos
            offset_bytes = archivo_obj['Cluster Inicial'] * self.fs.tamano_cluster
            bytes_a_leer = archivo_obj['Tamaño']

            with archivo_mutex:
                with open(self.fs.imagen_archivo, 'rb') as img:
                    img.seek(offset_bytes)
                    data = img.read(bytes_a_leer)
            
            with open(ruta_local, 'wb') as out:
                out.write(data)
            
            return True, f"Archivo guardado en: {ruta_local}"

        except Exception as e:
            return False, f"Error al copiar: {e}"

    def copiar_a_fiunam(self, ruta_origen):
        """ Copia un archivo de tu PC al FS virtual (Asignación Contigua) """
        if not os.path.exists(ruta_origen):
            return False, "Archivo origen no existe."

        try:
            # Preparar datos
            tamano_archivo = os.path.getsize(ruta_origen)
            nombre_orig = os.path.basename(ruta_origen)
            nombre_base, ext = os.path.splitext(nombre_orig)
            nombre_final = (nombre_base + ext)[:14]
            
            try:
                nombre_bytes = nombre_final.encode('ascii')
            except UnicodeEncodeError:
                return False, "El nombre debe contener solo caracteres ASCII."

            # Calcular clusters necesarios
            self.fs.leer_superbloque()
            clusters_necesarios = (tamano_archivo + self.fs.tamano_cluster - 1) // self.fs.tamano_cluster
            if tamano_archivo == 0: 
                clusters_necesarios = 1

            # Buscar espacio contiguo
            mapa = self.fs._obtener_mapa_clusters()
            start_cluster = -1
            contador = 0
            inicio_busqueda = self.fs.clusters_directorio + 1
            
            for i in range(inicio_busqueda, self.fs.total_clusters):
                if not mapa[i]:
                    if contador == 0: 
                        start_cluster = i
                    contador += 1
                    if contador == clusters_necesarios:
                        break
                else:
                    contador = 0
                    start_cluster = -1
            
            if contador < clusters_necesarios:
                return False, "No hay espacio contiguo suficiente en el disco."

            # Escribir DATOS
            with open(ruta_origen, 'rb') as f_src:
                datos = f_src.read()

            with archivo_mutex:
                with open(self.fs.imagen_archivo, 'r+b') as img:
                    # 1. Escribir contenido en clusters de datos
                    pos_datos = start_cluster * self.fs.tamano_cluster
                    img.seek(pos_datos)
                    datos_padding = datos + b'\x00' * ((clusters_necesarios * self.fs.tamano_cluster) - len(datos))
                    img.write(datos_padding)

                    # 2. Crear entrada en directorio
                    slot_encontrado = False
                    for cl_dir in range(self.fs.clusters_directorio):
                        base_dir = (SUPERBLOQUE_CLUSTER + 1 + cl_dir) * self.fs.tamano_cluster
                        img.seek(base_dir)
                        buff_dir = bytearray(img.read(self.fs.tamano_cluster))
                        
                        for offset in range(0, self.fs.tamano_cluster, TAMANO_ENTRADA):
                            tipo = buff_dir[offset:offset+1]
                            nombre_slot = buff_dir[offset+1:offset+15]
                            
                            if tipo == EMPTY_MARK or nombre_slot == EMPTY_NAME_MARKER:
                                nueva_entrada = bytearray(64)
                                nueva_entrada[0:1] = FILE_MARK
                                nueva_entrada[1:15] = nombre_bytes.ljust(14, b'\x00')
                                nueva_entrada[16:20] = struct.pack('<I', start_cluster)
                                nueva_entrada[20:24] = struct.pack('<I', tamano_archivo)
                                
                                fecha_str = datetime.now().strftime("%Y%m%d%H%M%S").encode('ascii')
                                nueva_entrada[24:38] = fecha_str
                                nueva_entrada[38:52] = fecha_str
                                
                                buff_dir[offset:offset+64] = nueva_entrada
                                img.seek(base_dir)
                                img.write(buff_dir)
                                slot_encontrado = True
                                break
                        if slot_encontrado: 
                            break
            
            if not slot_encontrado:
                return False, "Directorio lleno (no hay slots libres)."
            else:
                return True, f"Archivo '{nombre_final}' escrito exitosamente en cluster {start_cluster}."

        except Exception as e:
            return False, f"Error: {e}"

    def eliminar(self, nombre_fiunam):
        """ Marca un archivo como eliminado en el directorio """
        try:
            self.fs.leer_superbloque()
            encontrado = False
            
            with archivo_mutex:
                with open(self.fs.imagen_archivo, 'r+b') as img:
                    for cl_dir in range(self.fs.clusters_directorio):
                        base_dir = (SUPERBLOQUE_CLUSTER + 1 + cl_dir) * self.fs.tamano_cluster
                        img.seek(base_dir)
                        buff_dir = bytearray(img.read(self.fs.tamano_cluster))
                        modificado = False

                        for offset in range(0, self.fs.tamano_cluster, TAMANO_ENTRADA):
                            nombre_slot = buff_dir[offset+1:offset+15].decode('ascii', errors='ignore').rstrip('\x00').strip()
                            tipo_slot = buff_dir[offset:offset+1]

                            if tipo_slot != EMPTY_MARK and nombre_slot == nombre_fiunam:
                                buff_dir[offset:offset+1] = EMPTY_MARK
                                buff_dir[offset+1:offset+15] = EMPTY_NAME_MARKER
                                buff_dir[offset+16:offset+64] = b'\x00' * 48
                                
                                modificado = True
                                encontrado = True
                                break
                        
                        if modificado:
                            img.seek(base_dir)
                            img.write(buff_dir)
                            break
            
            if encontrado:
                return True, f"Archivo '{nombre_fiunam}' eliminado."
            else:
                return False, f"Archivo '{nombre_fiunam}' no encontrado."

        except Exception as e:
            return False, f"Error: {e}"


# -----------------------------------------------------
# Interfaz Gráfica con Tkinter
# -----------------------------------------------------

class FiUnamFSGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("⚡ FiUnamFS - Sistema de Archivos Multihilos")
        self.root.geometry("1400x800")
        
        self.bg_dark = "#0a0e27"
        self.bg_card = "#1a1f3a"
        self.accent_blue = "#6366f1"
        self.accent_pink = "#ec4899"
        self.text_white = "#ffffff"
        self.text_gray = "#94a3b8"
        self.border_color = "#2d3358"
        
        self.root.configure(bg=self.bg_dark)
        
        # Fuentes
        self.font_title = Font(family="Segoe UI", size=32, weight="bold")
        self.font_subtitle = Font(family="Segoe UI", size=12)
        self.font_card = Font(family="Segoe UI", size=11, weight="bold")
        self.font_normal = Font(family="Segoe UI", size=10)
        
        # Sistema de archivos
        self.sistema = None
        self.operaciones = None
        
        self.crear_interfaz()
        self.inicializar_sistema()
        
    def crear_interfaz(self):
        # Header
        header_frame = tk.Frame(self.root, bg=self.bg_dark, height=150)
        header_frame.pack(fill=tk.X, pady=(20, 10))
        
        title_label = tk.Label(
            header_frame,
            text="⚡ FiUnamFS",
            font=self.font_title,
            bg=self.bg_dark,
            fg=self.accent_blue
        )
        title_label.pack()
        
        subtitle = tk.Label(
            header_frame,
            text="Sistema de Archivos Multihilos",
            font=self.font_subtitle,
            bg=self.bg_dark,
            fg=self.text_gray
        )
        subtitle.pack()
        
        version = tk.Label(
            header_frame,
            text="v26-1",
            font=self.font_normal,
            bg=self.bg_card,
            fg=self.accent_blue,
            padx=15,
            pady=5
        )
        version.pack(pady=10)
        
        # Contenedor principal
        main_container = tk.Frame(self.root, bg=self.bg_dark)
        main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        # Sidebar (izquierda)
        sidebar = tk.Frame(main_container, bg=self.bg_dark, width=250)
        sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 15))
        
        # Botones de acción
        self.crear_boton_accion(sidebar, "📋", "Listar Archivos", 
                               "Explorar contenido del sistema", 
                               self.listar_directorio)
        
        self.crear_boton_accion(sidebar, "📥", "Exportar", 
                               "Copiar desde FiUnamFS", 
                               self.abrir_modal_exportar)
        
        self.crear_boton_accion(sidebar, "📤", "Importar", 
                               "Copiar a FiUnamFS", 
                               self.abrir_modal_importar)
        
        self.crear_boton_accion(sidebar, "🗑️", "Eliminar", 
                               "Borrar archivo del sistema", 
                               self.abrir_modal_eliminar)
        
        # Área principal (derecha)
        content_area = tk.Frame(main_container, bg=self.bg_card, relief=tk.FLAT)
        content_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # Header del contenido
        content_header = tk.Frame(content_area, bg=self.bg_card, height=80)
        content_header.pack(fill=tk.X, padx=20, pady=20)
        
        tk.Label(
            content_header,
            text="Archivos del Sistema",
            font=Font(family="Segoe UI", size=18, weight="bold"),
            bg=self.bg_card,
            fg=self.text_white
        ).pack(side=tk.LEFT)
        
        # Estadísticas
        stats_frame = tk.Frame(content_header, bg=self.bg_card)
        stats_frame.pack(side=tk.RIGHT)
        
        self.stat_archivos = self.crear_stat(stats_frame, "0", "Archivos")
        self.stat_tamano = self.crear_stat(stats_frame, "0", "KB Totales")
        
        # Tabla de archivos
        table_frame = tk.Frame(content_area, bg=self.bg_card)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 20))
        
        # Scrollbar
        scrollbar = ttk.Scrollbar(table_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Treeview con estilo
        style = ttk.Style()
        style.theme_use('clam')
        style.configure("Custom.Treeview",
                       background=self.bg_card,
                       foreground=self.text_white,
                       fieldbackground=self.bg_card,
                       borderwidth=0,
                       font=self.font_normal,
                       rowheight=30)
        style.configure("Custom.Treeview.Heading",
                       background=self.accent_blue,
                       foreground=self.text_white,
                       font=Font(family="Segoe UI", size=10, weight="bold"))
        style.map('Custom.Treeview',
                 background=[('selected', self.accent_blue)])
        
        columns = ('Icono', 'Nombre', 'Tamaño', 'Cluster', 'Creación', 'Modificación')
        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show='headings',
            style="Custom.Treeview",
            yscrollcommand=scrollbar.set
        )
        
        scrollbar.config(command=self.tree.yview)
        
        # Configurar columnas
        self.tree.heading('Icono', text='')
        self.tree.heading('Nombre', text='Nombre')
        self.tree.heading('Tamaño', text='Tamaño')
        self.tree.heading('Cluster', text='Cluster')
        self.tree.heading('Creación', text='Creación')
        self.tree.heading('Modificación', text='Modificación')
        
        self.tree.column('Icono', width=50, anchor=tk.CENTER)
        self.tree.column('Nombre', width=200)
        self.tree.column('Tamaño', width=120)
        self.tree.column('Cluster', width=100, anchor=tk.CENTER)
        self.tree.column('Creación', width=150)
        self.tree.column('Modificación', width=150)
        
        self.tree.pack(fill=tk.BOTH, expand=True)
        
        # Mensaje vacío inicial
        self.mensaje_vacio = tk.Label(
            table_frame,
            text="📁\n\nSistema Vacío\n\nHaz clic en 'Listar Archivos' para cargar el contenido",
            font=Font(family="Segoe UI", size=12),
            bg=self.bg_card,
            fg=self.text_gray,
            justify=tk.CENTER
        )
        
    def crear_boton_accion(self, parent, icono, titulo, descripcion, comando):
        frame = tk.Frame(parent, bg=self.bg_card, relief=tk.FLAT, 
                        borderwidth=1, highlightthickness=1,
                        highlightbackground=self.border_color)
        frame.pack(fill=tk.X, pady=8)
        
        btn_frame = tk.Frame(frame, bg=self.bg_card)
        btn_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)
        
        tk.Label(
            btn_frame,
            text=icono,
            font=Font(size=24),
            bg=self.bg_card
        ).pack()
        
        tk.Label(
            btn_frame,
            text=titulo,
            font=self.font_card,
            bg=self.bg_card,
            fg=self.text_white
        ).pack(pady=(8, 2))
        
        tk.Label(
            btn_frame,
            text=descripcion,
            font=Font(family="Segoe UI", size=8),
            bg=self.bg_card,
            fg=self.text_gray
        ).pack()
        
        frame.bind("<Button-1>", lambda e: comando())
        btn_frame.bind("<Button-1>", lambda e: comando())
        for child in btn_frame.winfo_children():
            child.bind("<Button-1>", lambda e: comando())
        
        # Efecto hover
        def on_enter(e):
            frame.config(highlightbackground=self.accent_blue)
        
        def on_leave(e):
            frame.config(highlightbackground=self.border_color)
        
        frame.bind("<Enter>", on_enter)
        frame.bind("<Leave>", on_leave)
        
    def crear_stat(self, parent, valor, etiqueta):
        frame = tk.Frame(parent, bg=self.bg_card)
        frame.pack(side=tk.LEFT, padx=15)
        
        valor_label = tk.Label(
            frame,
            text=valor,
            font=Font(family="Segoe UI", size=20, weight="bold"),
            bg=self.bg_card,
            fg=self.accent_blue
        )
        valor_label.pack()
        
        tk.Label(
            frame,
            text=etiqueta,
            font=Font(family="Segoe UI", size=8),
            bg=self.bg_card,
            fg=self.text_gray
        ).pack()
        
        return valor_label
    
    def inicializar_sistema(self):
        if not os.path.exists(ARCHIVO_IMAGEN):
            ruta = filedialog.askopenfilename(
                title="Seleccionar archivo fiunamfs.img",
                filetypes=[("Imagen FiUnamFS", "*.img"), ("Todos", "*.*")]
            )
            if not ruta:
                messagebox.showerror("Error", "No se seleccionó archivo. La aplicación se cerrará.")
                self.root.quit()
                return
            
            self.sistema = SistemaArchivosFiUnamFS(ruta)
        else:
            self.sistema = SistemaArchivosFiUnamFS(ARCHIVO_IMAGEN)
        
        if not self.sistema.verificar_existencia_imagen():
            messagebox.showerror("Error", "El archivo no es válido.")
            self.root.quit()
            return
        
        try:
            self.sistema.leer_superbloque()
            self.operaciones = OperacionesFS(self.sistema)
        except Exception as e:
            messagebox.showerror("Error", f"Error al validar sistema: {e}")
            self.root.quit()
    
    def listar_directorio(self):
        def tarea():
            try:
                archivos = self.operaciones.listar()
                self.root.after(0, lambda: self.actualizar_tabla(archivos))
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("Error", f"Error al listar: {e}"))
        
        threading.Thread(target=tarea, daemon=True).start()
    
    def actualizar_tabla(self, archivos):
        # Limpiar tabla
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        if not archivos:
            self.mensaje_vacio.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
            self.stat_archivos.config(text="0")
            self.stat_tamano.config(text="0")
            return
        
        self.mensaje_vacio.place_forget()
        
        # Mapeo de iconos
        iconos = {
            '.py': '🐍',
            '.txt': '📝',
            '.pdf': '📄',
            '.jpg': '🖼️',
            '.png': '🖼️',
            '.gif': '🎞️',
            '.zip': '📦',
            '.rar': '📦',
            '.doc': '📘',
            '.docx': '📘',
            '.xls': '📗',
            '.xlsx': '📗',
            '.mp3': '🎵',
            '.mp4': '🎬',
            '.c': '⚙️',
            '.cpp': '⚙️',
            '.java': '☕',
            '.js': '📜',
            '.html': '🌐',
            '.css': '🎨',
        }
        
        total_bytes = 0
        for archivo in archivos:
            ext = os.path.splitext(archivo['Nombre'])[1].lower()
            icono = iconos.get(ext, '📄')
            
            tamano_kb = archivo['Tamaño'] / 1024
            fecha_creacion = self.formatear_fecha(archivo['Fecha Creación'])
            fecha_mod = self.formatear_fecha(archivo['Fecha Modificación'])
            
            self.tree.insert('', tk.END, values=(
                icono,
                archivo['Nombre'],
                f"{tamano_kb:.2f} KB",
                archivo['Cluster Inicial'],
                fecha_creacion,
                fecha_mod
            ))
            
            total_bytes += archivo['Tamaño']
        
        self.stat_archivos.config(text=str(len(archivos)))
        self.stat_tamano.config(text=f"{total_bytes/1024:.1f}")
        
        self.mostrar_toast(f"✅ {len(archivos)} archivos cargados", "success")
    
    def formatear_fecha(self, fecha):
        if len(fecha) == 14:
            return f"{fecha[6:8]}/{fecha[4:6]}/{fecha[0:4]} {fecha[8:10]}:{fecha[10:12]}"
        return fecha
    
    def abrir_modal_exportar(self):
        modal = tk.Toplevel(self.root)
        modal.title("📥 Exportar Archivo")
        modal.geometry("500x300")
        modal.configure(bg=self.bg_card)
        modal.transient(self.root)
        modal.grab_set()
        
        tk.Label(
            modal,
            text="📥 Exportar Archivo",
            font=Font(family="Segoe UI", size=18, weight="bold"),
            bg=self.bg_card,
            fg=self.text_white
        ).pack(pady=20)
        
        tk.Label(
            modal,
            text="Copiar desde FiUnamFS al sistema local",
            font=self.font_normal,
            bg=self.bg_card,
            fg=self.text_gray
        ).pack()
        
        frame = tk.Frame(modal, bg=self.bg_card)
        frame.pack(pady=20, padx=40, fill=tk.BOTH, expand=True)
        
        tk.Label(frame, text="Nombre del archivo:", bg=self.bg_card, 
                fg=self.text_white, font=self.font_normal).pack(anchor=tk.W, pady=(0, 5))
        entry_nombre = tk.Entry(frame, font=self.font_normal, bg=self.bg_dark, 
                               fg=self.text_white, insertbackground=self.text_white)
        entry_nombre.pack(fill=tk.X, pady=(0, 15))
        
        tk.Label(frame, text="Directorio destino (opcional):", bg=self.bg_card,
                fg=self.text_white, font=self.font_normal).pack(anchor=tk.W, pady=(0, 5))
        
        dir_frame = tk.Frame(frame, bg=self.bg_card)
        dir_frame.pack(fill=tk.X)
        
        entry_destino = tk.Entry(dir_frame, font=self.font_normal, bg=self.bg_dark,
                                fg=self.text_white, insertbackground=self.text_white)
        entry_destino.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        
        def seleccionar_directorio():
            directorio = filedialog.askdirectory(title="Seleccionar directorio destino")
            if directorio:
                entry_destino.delete(0, tk.END)
                entry_destino.insert(0, directorio)
        
        tk.Button(
            dir_frame,
            text="📁",
            command=seleccionar_directorio,
            bg=self.bg_dark,
            fg=self.text_white,
            font=self.font_normal,
            padx=10,
            relief=tk.FLAT,
            cursor="hand2"
        ).pack(side=tk.LEFT)
        
        def exportar():
            nombre = entry_nombre.get().strip()
            if not nombre:
                messagebox.showwarning("Advertencia", "Ingresa el nombre del archivo")
                return
            
            destino = entry_destino.get().strip() or None
            
            def tarea():
                exito, mensaje = self.operaciones.copiar_a_pc(nombre, destino)
                if exito:
                    self.root.after(0, lambda: self.mostrar_toast(mensaje, "success"))
                    self.root.after(0, modal.destroy)
                else:
                    self.root.after(0, lambda: messagebox.showerror("Error", mensaje))
            
            threading.Thread(target=tarea, daemon=True).start()
        
        btn_frame = tk.Frame(modal, bg=self.bg_card)
        btn_frame.pack(pady=20)
        
        tk.Button(
            btn_frame,
            text="Exportar",
            command=exportar,
            bg=self.accent_blue,
            fg=self.text_white,
            font=Font(family="Segoe UI", size=10, weight="bold"),
            padx=30,
            pady=10,
            relief=tk.FLAT,
            cursor="hand2"
        ).pack(side=tk.LEFT, padx=5)
        
        tk.Button(
            btn_frame,
            text="Cancelar",
            command=modal.destroy,
            bg=self.bg_dark,
            fg=self.text_gray,
            font=Font(family="Segoe UI", size=10),
            padx=30,
            pady=10,
            relief=tk.FLAT,
            cursor="hand2"
        ).pack(side=tk.LEFT, padx=5)
    
    def abrir_modal_importar(self):
        archivo = filedialog.askopenfilename(
            title="Seleccionar archivo a importar",
            filetypes=[("Todos los archivos", "*.*")]
        )
        
        if not archivo:
            return
        
        # Mostrar progreso
        self.mostrar_toast("📤 Importando archivo...", "info")
        
        def tarea():
            exito, mensaje = self.operaciones.copiar_a_fiunam(archivo)
            if exito:
                self.root.after(0, lambda: self.mostrar_toast(mensaje, "success"))
                self.root.after(0, self.listar_directorio)
            else:
                self.root.after(0, lambda: messagebox.showerror("Error", mensaje))
        
        threading.Thread(target=tarea, daemon=True).start()
    
    def abrir_modal_eliminar(self):
        modal = tk.Toplevel(self.root)
        modal.title("🗑️ Eliminar Archivo")
        modal.geometry("500x250")
        modal.configure(bg=self.bg_card)
        modal.transient(self.root)
        modal.grab_set()
        
        tk.Label(
            modal,
            text="🗑️ Eliminar Archivo",
            font=Font(family="Segoe UI", size=18, weight="bold"),
            bg=self.bg_card,
            fg=self.text_white
        ).pack(pady=20)
        
        tk.Label(
            modal,
            text="Esta acción no se puede deshacer",
            font=self.font_normal,
            bg=self.bg_card,
            fg="#ef4444"
        ).pack()
        
        frame = tk.Frame(modal, bg=self.bg_card)
        frame.pack(pady=20, padx=40, fill=tk.BOTH, expand=True)
        
        tk.Label(frame, text="Nombre del archivo:", bg=self.bg_card,
                fg=self.text_white, font=self.font_normal).pack(anchor=tk.W, pady=(0, 5))
        entry_nombre = tk.Entry(frame, font=self.font_normal, bg=self.bg_dark,
                               fg=self.text_white, insertbackground=self.text_white)
        entry_nombre.pack(fill=tk.X)
        
        def eliminar():
            nombre = entry_nombre.get().strip()
            if not nombre:
                messagebox.showwarning("Advertencia", "Ingresa el nombre del archivo")
                return
            
            if not messagebox.askyesno("Confirmar", f"¿Eliminar '{nombre}'?\n\nEsta acción no se puede deshacer."):
                return
            
            def tarea():
                exito, mensaje = self.operaciones.eliminar(nombre)
                if exito:
                    self.root.after(0, lambda: self.mostrar_toast(mensaje, "success"))
                    self.root.after(0, self.listar_directorio)
                    self.root.after(0, modal.destroy)
                else:
                    self.root.after(0, lambda: messagebox.showerror("Error", mensaje))
            
            threading.Thread(target=tarea, daemon=True).start()
        
        btn_frame = tk.Frame(modal, bg=self.bg_card)
        btn_frame.pack(pady=20)
        
        tk.Button(
            btn_frame,
            text="Eliminar",
            command=eliminar,
            bg="#ef4444",
            fg=self.text_white,
            font=Font(family="Segoe UI", size=10, weight="bold"),
            padx=30,
            pady=10,
            relief=tk.FLAT,
            cursor="hand2"
        ).pack(side=tk.LEFT, padx=5)
        
        tk.Button(
            btn_frame,
            text="Cancelar",
            command=modal.destroy,
            bg=self.bg_dark,
            fg=self.text_gray,
            font=Font(family="Segoe UI", size=10),
            padx=30,
            pady=10,
            relief=tk.FLAT,
            cursor="hand2"
        ).pack(side=tk.LEFT, padx=5)
    
    def mostrar_toast(self, mensaje, tipo="success"):
        """Muestra un mensaje toast temporal"""
        toast = tk.Toplevel(self.root)
        toast.overrideredirect(True)
        
        self.root.update_idletasks()
        x = self.root.winfo_x() + self.root.winfo_width() - 400
        y = self.root.winfo_y() + self.root.winfo_height() - 100
        toast.geometry(f"380x80+{x}+{y}")
        
        if tipo == "success":
            color = "#22c55e"
        elif tipo == "error":
            color = "#ef4444"
        else:
            color = self.accent_blue
        
        frame = tk.Frame(toast, bg=self.bg_card, highlightthickness=2, 
                        highlightbackground=color)
        frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        
        tk.Label(
            frame,
            text=mensaje,
            bg=self.bg_card,
            fg=self.text_white,
            font=self.font_normal,
            wraplength=350,
            justify=tk.LEFT
        ).pack(pady=20, padx=20)
        
        # Desaparecer después de 3 segundos
        self.root.after(3000, toast.destroy)

# -----------------------------------------------------
# MAIN
# -----------------------------------------------------
def main():
    root = tk.Tk()
    
    # Centrar ventana
    root.update_idletasks()
    width = root.winfo_width()
    height = root.winfo_height()
    x = (root.winfo_screenwidth() // 2) - (width // 2)
    y = (root.winfo_screenheight() // 2) - (height // 2)
    root.geometry(f'{width}x{height}+{x}+{y}')
    
    app = FiUnamFSGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
