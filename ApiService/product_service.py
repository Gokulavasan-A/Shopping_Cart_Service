from CommonHelper.execute_sp import fetch_all

def get_all_products():
    sql = "SELECT * FROM fn_get_all_products_in_stock()"
    rows = fetch_all(sql)
    return rows