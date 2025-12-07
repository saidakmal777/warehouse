from tkinter import *
from tkinter import ttk, messagebox, filedialog
import sqlite3
import csv
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from datetime import datetime

# --- CRITICAL FIX: Ensure Foreign Keys are ON ---
DB_NAME = "warehouse.db"
try:
    conn = sqlite3.connect(DB_NAME)
    # CRITICAL: This line enforces Foreign Key constraints for integrity
    conn.execute("PRAGMA foreign_keys = ON")
    cursor = conn.cursor()
except sqlite3.Error as e:
    print(f"Database connection error: {e}")
    exit()

# === 1. Database Schema Setup ===
# The setup code is run here, ensuring tables exist on startup.

cursor.execute("""
CREATE TABLE IF NOT EXISTS Suppliers (
    supplier_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS Warehouses (
    warehouse_id INTEGER PRIMARY KEY AUTOINCREMENT,
    location_name TEXT NOT NULL,
    address TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS Products (
    product_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    unit_price REAL NOT NULL,
    supplier_id INTEGER,
    FOREIGN KEY (supplier_id) REFERENCES Suppliers(supplier_id)
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS Stock (
    stock_id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    warehouse_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    last_update TEXT,
    FOREIGN KEY (product_id) REFERENCES Products(product_id),
    FOREIGN KEY (warehouse_id) REFERENCES Warehouses(warehouse_id)
)
""")
conn.commit()

# === 2. Validation Functions (Core Logic) ===

def validate_numeric(value, field_name):
    """Checks if a value is a valid non-negative number."""
    try:
        if float(value) < 0:
            messagebox.showerror("Validation Error", f"{field_name} must be non-negative.")
            return False
        return True
    except ValueError:
        messagebox.showerror("Validation Error", f"{field_name} must be a number.")
        return False

def validate_mandatory(value, field_name):
    """Checks if a value is not empty or just whitespace."""
    if not value.strip():
        messagebox.showerror("Validation Error", f"{field_name} is mandatory.")
        return False
    return True

def validate_foreign_key(value, table, column, field_name):
    """Checks if the ID exists in the referenced table."""
    if value and str(value).strip():
        try:
            int(value) # Ensure the key is an integer before checking the DB
        except ValueError:
            messagebox.showerror("Validation Error", f"{field_name} must be an integer.")
            return False

        cursor.execute(f"SELECT {column} FROM {table} WHERE {column}=?", (value,))
        if not cursor.fetchone():
            messagebox.showerror("Validation Error", f"Invalid {field_name}. ID does not exist in the {table} table.")
            return False
    return True

# === 3. Generic Sub-Window Function (GUI & CRUD) ===

def create_sub_window(table_name, fields, foreign_keys=None):
    win = Toplevel()
    win.title(f"Manage {table_name}")
    win.geometry("850x600")

    # --- Form Section ---
    form = LabelFrame(win, text=f"{table_name} Form", padx=10, pady=10)
    form.pack(fill="x", padx=10, pady=10)
    entries = {}
    for i, (field, field_type) in enumerate(fields.items()):
        if i == 0: continue # Skip PK field in form
        
        Label(form, text=field.replace('_', ' ').title()).grid(row=i, column=0, padx=10, pady=5, sticky="e")
        entry = Entry(form, width=50)
        entry.grid(row=i, column=1, padx=10, pady=5)
        entries[field] = entry

    # --- Treeview ---
    cols = list(fields.keys())
    tree = ttk.Treeview(win, columns=cols, show="headings")
    for c in cols:
        tree.heading(c, text=c.replace('_', ' ').title())
        tree.column(c, width=100)
    tree.pack(fill="both", expand=True, padx=10, pady=10)

    # === Sorting Logic ===
    def treeview_sort_column(tv, col, reverse):
        l = [(tv.set(k, col), k) for k in tv.get_children('')]
        
        try:
            # Attempt to sort numerically (for IDs, Price, Quantity)
            l.sort(key=lambda t: float(t[0]), reverse=reverse)
        except ValueError:
            # Fallback to alphabetical sort (for Names, Text)
            l.sort(key=lambda t: t[0], reverse=reverse)

        # Rearrange the items in the Treeview
        for index, (val, k) in enumerate(l):
            tv.move(k, '', index)

        # Update heading icon and command
        icon = ' ▲' if reverse else ' ▼'
        tv.heading(col, text=f"{col.replace('_', ' ').title()}{icon}", 
                   command=lambda: treeview_sort_column(tv, col, not reverse))

    # Bind the sorting function to all column headings
    for col in cols:
        tree.heading(col, text=col.replace('_', ' ').title(), command=lambda c=col: treeview_sort_column(tree, c, False))
    # =====================

    def refresh_table():
        for row in tree.get_children():
            tree.delete(row)
        cursor.execute(f"SELECT * FROM {table_name}")
        for r in cursor.fetchall():
            tree.insert("", "end", values=r)

    def clear_entries():
        for e in entries.values():
            e.delete(0, END)

    def validate_data(data, for_import=False):
        """Combined validation check for input and import."""
        # Note: data here is a dictionary of field: value
        for field, value in data.items():
            if field in ["name", "location_name"]:
                 if not validate_mandatory(value, field.replace('_', ' ')): return False
            
            if field in ["unit_price", "quantity"] and value:
                if not validate_numeric(value, field.replace('_', ' ')): return False
            
            if field == "supplier_id":
                if not validate_foreign_key(value, "Suppliers", "supplier_id", "Supplier ID"): return False
            
            if field == "product_id":
                if not validate_foreign_key(value, "Products", "product_id", "Product ID"): return False
            
            if field == "warehouse_id":
                if not validate_foreign_key(value, "Warehouses", "warehouse_id", "Warehouse ID"): return False
        return True

    def save_record():
        data = {field: entries[field].get() for field in fields if field != cols[0]}
        
        # Insert current time for Stock table
        if table_name == "Stock":
            data['last_update'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Perform validation on data that will be inserted
        if not validate_data(data):
            return

        columns_no_pk = ", ".join(data.keys())
        placeholders = ", ".join(["?" for _ in data])
        # Insert NULL for AUTOINCREMENT PK
        values = tuple(data[field] if data[field] else None for field in data)
        
        sql = f"INSERT INTO {table_name} ({columns_no_pk}) VALUES ({placeholders})"
        try:
            cursor.execute(sql, values)
            conn.commit()
            messagebox.showinfo("Success", f"{table_name} added successfully.")
            refresh_table()
            clear_entries()
        except sqlite3.Error as e:
            messagebox.showerror("Database Error", f"Could not insert record: {e}")

    def edit_record():
        selected = tree.focus()
        if not selected:
            messagebox.showwarning("Warning", "Select a row to edit.")
            return
        values = tree.item(selected)["values"]
        
        # Populate form for editing (skip the PK ID at index 0)
        for i, field in enumerate(cols):
            if i > 0:
                entries[field].delete(0, END)
                entries[field].insert(0, values[i])
                
        # Change button command to update
        save_btn.config(text="Update", command=lambda: update_record(values[0]))

    def update_record(id_value):
        data = {field: entries[field].get() for field in fields if field != cols[0]}
        
        if table_name == "Stock":
            data['last_update'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not validate_data(data):
            return
        
        set_clause = ", ".join([f"{field}=?" for field in data.keys()])
        values = tuple(data[field] if data[field] else None for field in data.keys()) + (id_value,)
        
        try:
            cursor.execute(f"UPDATE {table_name} SET {set_clause} WHERE {cols[0]}=?", values)
            conn.commit()
            messagebox.showinfo("Success", f"{table_name} updated successfully.")
            refresh_table()
            clear_entries()
            save_btn.config(text="Add", command=save_record) # Revert button
        except sqlite3.Error as e:
            messagebox.showerror("Database Error", f"Could not update record: {e}")

    def delete_record():
        selected = tree.focus()
        if not selected:
            messagebox.showwarning("Warning", "Select a row to delete.")
            return
        id_value = tree.item(selected)["values"][0]
        
        if messagebox.askyesno("Confirm Deletion", f"Are you sure you want to delete ID {id_value}?"):
            try:
                cursor.execute(f"DELETE FROM {table_name} WHERE {cols[0]}=?", (id_value,))
                conn.commit()
                messagebox.showinfo("Success", "Record deleted successfully.")
                refresh_table()
            except sqlite3.IntegrityError:
                messagebox.showerror("Error", "Cannot delete record because it is referenced by other tables (Foreign Key Constraint).")
            except sqlite3.Error as e:
                 messagebox.showerror("Database Error", f"Could not delete record: {e}")

    def export_csv():
        file = filedialog.asksaveasfilename(defaultextension=".csv")
        if not file:
            return
        cursor.execute(f"SELECT * FROM {table_name}")
        rows = cursor.fetchall()
        
        # Use column names without the PK for export
        export_cols = [c for c in cols if c != cols[0]]
        
        with open(file, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(export_cols) 
            
            # Write rows without the PK ID
            writer.writerows([row[1:] for row in rows]) 
        messagebox.showinfo("Export", "Data exported successfully.")

    def import_csv():
        file = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv")])
        if not file: return

        try:
            with open(file, 'r', newline='') as f:
                reader = csv.DictReader(f)
                
                # Check 1: Column Count/Names
                import_fields = list(reader.fieldnames)
                expected_fields = [f for f in cols if f != cols[0]]
                if set(import_fields) != set(expected_fields):
                    messagebox.showerror("Error", "CSV columns do not match expected table structure.")
                    return

                # Check 2: Data Validation and Insertion
                imported_rows = 0
                for row in reader:
                    # Data validation check
                    if not validate_data(row, for_import=True):
                         messagebox.showerror("Import Failed", f"Validation failed for a row. Aborting import.")
                         return
                    
                    placeholders = ', '.join(['?'] * len(row))
                    columns = ', '.join(row.keys())
                    values = tuple(row[field] if row[field] else None for field in row.keys())
                    
                    # Insert NULL for AUTOINCREMENT PK
                    sql = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"
                    cursor.execute(sql, values)
                    imported_rows += 1
                
                conn.commit()
                refresh_table()
                messagebox.showinfo("Import", f"Successfully imported {imported_rows} rows.")

        except Exception as e:
            messagebox.showerror("Import Error", f"An error occurred during import: {e}")

    def show_related():
        """Handles the foreign key viewing requirement."""
        selected = tree.focus()
        if not selected:
            messagebox.showwarning("Warning", "Select a row to view related data.")
            return
        
        id_value = tree.item(selected)["values"][0]
        related_win = Toplevel()
        related_win.title(f"Related Data for {table_name} ID {id_value}")
        related_win.geometry("600x400")
        related_tree = ttk.Treeview(related_win, show="headings")
        related_tree.pack(fill="both", expand=True, padx=10, pady=10)

        cols_related = []
        if table_name == "Products":
            # Show Stock associated with this product
            cursor.execute("SELECT * FROM Stock WHERE product_id=?", (id_value,))
            cols_related = ["stock_id", "product_id", "warehouse_id", "quantity", "last_update"]
        elif table_name == "Warehouses":
            # Show Stock associated with this warehouse
            cursor.execute("SELECT * FROM Stock WHERE warehouse_id=?", (id_value,))
            cols_related = ["stock_id", "product_id", "warehouse_id", "quantity", "last_update"]
        elif table_name == "Suppliers":
            # Show Products supplied by this supplier
            cursor.execute("SELECT * FROM Products WHERE supplier_id=?", (id_value,))
            cols_related = ["product_id", "name", "description", "unit_price", "supplier_id"]
        # Stock table: Show related Product details
        elif table_name == "Stock":
            product_id_fk = tree.item(selected)["values"][1]
            cursor.execute("SELECT * FROM Products WHERE product_id=?", (product_id_fk,))
            cols_related = ["product_id", "name", "description", "unit_price", "supplier_id"]

        for c in cols_related:
            related_tree.heading(c, text=c.replace('_', ' ').title())
            related_tree.column(c, width=100)
        for r in cursor.fetchall():
            related_tree.insert("", "end", values=r)

    # --- Buttons ---
    btn_frame = Frame(win)
    btn_frame.pack(fill="x", padx=10, pady=5)
    save_btn = Button(btn_frame, text="Add", command=save_record, bg="#196E78", fg="white", width=10)
    save_btn.pack(side=LEFT, padx=5)
    Button(btn_frame, text="Edit", command=edit_record, bg="#196E78", fg="white", width=10).pack(side=LEFT, padx=5)
    Button(btn_frame, text="Delete", command=delete_record, bg="#196E78", fg="white", width=10).pack(side=LEFT, padx=5)
    Button(btn_frame, text="Export CSV", command=export_csv, bg="#196E78", fg="white", width=12).pack(side=LEFT, padx=5)
    Button(btn_frame, text="Import CSV", command=import_csv, bg="#196E78", fg="white", width=12).pack(side=LEFT, padx=5)
    Button(btn_frame, text="Clear", command=clear_entries, bg="#196E78", fg="white", width=10).pack(side=LEFT, padx=5)
    if foreign_keys:
        Button(btn_frame, text="Show Related", command=show_related, bg="#196E78", fg="white", width=12).pack(side=LEFT, padx=5)

    refresh_table()

# === 4. Report Window (Pandas & Matplotlib) ===
def open_reports_window():
    win = Toplevel()
    win.title("Reports and Analytics")
    win.geometry("900x700")

    # Frame for buttons
    btn_frame = Frame(win)
    btn_frame.pack(fill="x", padx=10, pady=10)

    # Frame for chart display
    chart_frame = Frame(win)
    chart_frame.pack(fill="both", expand=True, padx=10, pady=10)
    
    # Placeholder for chart canvas
    canvas_widget = None 

    def show_report(report_type):
        nonlocal canvas_widget
        
        # Clear previous chart
        if canvas_widget:
            canvas_widget.destroy()

        fig, ax = plt.subplots(figsize=(8, 5))
        
        if report_type == "summary":
            # Report 1: Total Products in Stock
            cursor.execute("SELECT p.name, SUM(s.quantity) as total FROM Stock s JOIN Products p ON s.product_id = p.product_id GROUP BY p.product_id ORDER BY total DESC")
            data = cursor.fetchall()
            df = pd.DataFrame(data, columns=["Product", "Total Quantity"])
            ax.bar(df["Product"], df["Total Quantity"], color='#196E78')
            ax.set_title("Total Inventory Quantity by Product")
            ax.set_xlabel("Product")
            ax.set_ylabel("Quantity (Units)")
            
        elif report_type == "best_selling":
            # Report 2: Top 5 Best-Selling (Most Stocked) Products
            cursor.execute("SELECT p.name, SUM(s.quantity) as total FROM Stock s JOIN Products p ON s.product_id = p.product_id GROUP BY p.product_id ORDER BY total DESC LIMIT 5")
            data = cursor.fetchall()
            df = pd.DataFrame(data, columns=["Product", "Total Quantity"])
            
            # Use Pandas to display a list
            table_info = ttk.Treeview(chart_frame, columns=["Product", "Total Quantity"], show="headings")
            table_info.heading("Product", text="Product")
            table_info.heading("Total Quantity", text="Total Quantity")
            table_info.column("Product", width=250)
            table_info.column("Total Quantity", width=250)
            for row in data:
                table_info.insert('', 'end', values=row)
            table_info.pack(fill="both", expand=True)
            return # Skip Matplotlib chart drawing

        elif report_type == "highest_value":
            # Report 3: Highest Stock Value per Warehouse
            cursor.execute("""
                SELECT w.location_name, SUM(s.quantity * p.unit_price) as total_value 
                FROM Stock s 
                JOIN Products p ON s.product_id = p.product_id 
                JOIN Warehouses w ON s.warehouse_id = w.warehouse_id 
                GROUP BY w.warehouse_id 
                ORDER BY total_value DESC
            """)
            data = cursor.fetchall()
            df = pd.DataFrame(data, columns=["Warehouse", "Total Value"])
            
            # Create a Pie Chart
            ax.pie(df["Total Value"], labels=df["Warehouse"], autopct='%1.1f%%', startangle=90)
            ax.set_title("Proportion of Total Inventory Value by Warehouse")
            ax.axis('equal') # Equal aspect ratio ensures that pie is drawn as a circle.

        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()

        # Embed Matplotlib figure into Tkinter
        canvas = FigureCanvasTkAgg(fig, master=chart_frame)
        canvas.draw()
        canvas_widget = canvas.get_tk_widget()
        canvas_widget.pack(fill="both", expand=True)
        plt.close(fig)

    # Report Buttons
    Button(btn_frame, text="Stock Summary (Bar Chart)", command=lambda: show_report("summary"), bg="#02577A", fg="white", width=25).pack(side=LEFT, padx=5)
    Button(btn_frame, text="Top 5 Most Stocked (List)", command=lambda: show_report("best_selling"), bg="#02577A", fg="white", width=25).pack(side=LEFT, padx=5)
    Button(btn_frame, text="Highest Value Stock (Pie Chart)", command=lambda: show_report("highest_value"), bg="#02577A", fg="white", width=25).pack(side=LEFT, padx=5)

    # Show the first report by default
    show_report("summary")


# === 5. Main Menu (Navigation Hub) ===
def open_main_menu():
    menu = Tk()
    menu.title("Main Menu - Warehouse Management System")
    menu.geometry("500x550")
    menu.configure(bg="#02577A")

    Label(menu, text="Warehouse Management System", font=("Arial", 18, "bold"), bg="#02577A", fg="white").pack(pady=30)
    Label(menu, text="Select a Module:", font=("Arial", 12), bg="#02577A", fg="white").pack(pady=10)

    # Define fields for each table (used by the generic sub-window function)
    SUPPLIERS_FIELDS = {"supplier_id": "INTEGER", "name": "TEXT", "contact": "TEXT"}
    PRODUCTS_FIELDS = {"product_id": "INTEGER", "name": "TEXT", "description": "TEXT", "unit_price": "REAL", "supplier_id": "INTEGER"}
    WAREHOUSES_FIELDS = {"warehouse_id": "INTEGER", "location_name": "TEXT", "address": "TEXT"}
    STOCK_FIELDS = {"stock_id": "INTEGER", "product_id": "INTEGER", "warehouse_id": "INTEGER", "quantity": "INTEGER", "last_update": "TEXT"}

    Button(menu, text="Manage Suppliers", command=lambda: create_sub_window("Suppliers", SUPPLIERS_FIELDS), bg="#196E78", fg="white", width=30).pack(pady=5)
    Button(menu, text="Manage Products", command=lambda: create_sub_window("Products", PRODUCTS_FIELDS, foreign_keys=True), bg="#196E78", fg="white", width=30).pack(pady=5)
    Button(menu, text="Manage Warehouses", command=lambda: create_sub_window("Warehouses", WAREHOUSES_FIELDS), bg="#196E78", fg="white", width=30).pack(pady=5)
    Button(menu, text="Manage Stock", command=lambda: create_sub_window("Stock", STOCK_FIELDS, foreign_keys=True), bg="#196E78", fg="white", width=30).pack(pady=5)
    
    # Reports button
    Button(menu, text="Reports & Analytics", command=open_reports_window, bg="#004D66", fg="white", width=30).pack(pady=15)
    
    # Exit button
    Button(menu, text="Exit", command=lambda: [conn.close(), menu.quit()], bg="gray", fg="white", width=30).pack(pady=20)

    menu.mainloop()

# === 6. Welcome Window (Splash Screen) ===
def open_welcome_window():
    splash = Tk()
    splash.title("Welcome")
    splash.geometry("400x250")
    splash.configure(bg="#00394D")
    
    # Center the window (simple method)
    splash.update_idletasks()
    width = splash.winfo_width()
    height = splash.winfo_height()
    x = (splash.winfo_screenwidth() // 2) - (width // 2)
    y = (splash.winfo_screenheight() // 2) - (height // 2)
    splash.geometry('{}x{}+{}+{}'.format(width, height, x, y))

    Label(splash, text="Welcome to Warehouse Manager v1.0", font=("Arial", 14, "bold"), bg="#00394D", fg="white").pack(pady=60)
    
    def transition_to_menu():
        splash.destroy()
        open_main_menu()

    Button(splash, text="Enter System", bg="#196E78", fg="white", width=15, command=transition_to_menu).pack(pady=20)
    
    splash.mainloop()

# === 7. Start App ===
if __name__ == '__main__':
    open_welcome_window()