"""
Streamlit tab for analyzing data from n8n_report_model_logs table.

This module provides tools to analyze execution data, including:
- Filtering by report groups
- Field selection from execution_data
- Data visualization and plotting
"""

import json
from typing import Any, Dict, List, Optional, Set

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from LLMJudges_frontend.src.utils import get_db_connection, get_logged_in_user


@st.cache_data(ttl=5)
def fetch_analysis_data(limit: int = 200) -> List[Dict[str, Any]]:
    """Fetch execution logs from database for analysis."""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            query = """
            SELECT * FROM n8n_report_model_logs 
            ORDER BY logged_at DESC 
            LIMIT %s
            """
            cur.execute(query, (limit,))
            colnames = [desc[0] for desc in cur.description]
            rows: List[Dict[str, Any]] = []
            for rec in cur.fetchall():
                row = {col: val for col, val in zip(colnames, rec)}
                # Parse JSON execution_data if it's a string
                exec_data = row.get("execution_data")
                if isinstance(exec_data, str):
                    try:
                        row["execution_data"] = json.loads(exec_data)
                    except Exception:
                        pass
                # Parse report_groups from string to list
                report_groups = row.get("report_groups")
                if isinstance(report_groups, str):
                    try:
                        row["report_groups"] = json.loads(report_groups)
                    except Exception:
                        # Handle cases like "[1,2,3]" or "1,2,3" or "[1, 2, 3]"
                        try:
                            cleaned = report_groups.strip().strip("[]").strip()
                            if cleaned:
                                row["report_groups"] = [
                                    int(x.strip())
                                    for x in cleaned.split(",")
                                    if x.strip().isdigit()
                                ]
                            else:
                                row["report_groups"] = []
                        except Exception:
                            row["report_groups"] = []
                elif report_groups is None:
                    row["report_groups"] = []
                rows.append(row)
            return rows


def extract_available_fields(rows: List[Dict[str, Any]]) -> Set[str]:
    """Extract all available field names from execution_data across all rows."""
    fields = set()
    for row in rows:
        exec_data = row.get("execution_data")
        if isinstance(exec_data, dict):
            # Get top-level keys
            for key in exec_data.keys():
                fields.add(key)
    return fields


def extract_nested_numeric_fields(rows: List[Dict[str, Any]]) -> Dict[str, str]:
    """
    Extract nested numeric fields from execution_data.
    Returns a dict mapping display names to field paths.
    """
    fields = {}
    
    # Check for common patterns in execution_data
    for row in rows:
        exec_data = row.get("execution_data")
        if not isinstance(exec_data, dict):
            continue
            
        # Check for mid_steps statistics
        if "mid_steps" in exec_data:
            mid_steps = exec_data["mid_steps"]
            if isinstance(mid_steps, list):
                fields["mid_steps_count"] = "mid_steps:count"
                
        # Check for any numeric fields at top level
        for key, value in exec_data.items():
            if isinstance(value, (int, float)):
                fields[f"execution_data.{key}"] = f"execution_data.{key}"
            elif isinstance(value, dict):
                # Check nested numeric fields
                for nested_key, nested_value in value.items():
                    if isinstance(nested_value, (int, float)):
                        fields[f"execution_data.{key}.{nested_key}"] = f"execution_data.{key}.{nested_key}"
    
    return fields


def get_field_value(row: Dict[str, Any], field_path: str) -> Optional[Any]:
    """
    Extract a field value from a row using a field path.
    Field path can be like 'mid_steps:count' or 'execution_data.key.nested_key'
    """
    if field_path == "mid_steps:count":
        exec_data = row.get("execution_data", {})
        if isinstance(exec_data, dict) and "mid_steps" in exec_data:
            mid_steps = exec_data["mid_steps"]
            if isinstance(mid_steps, list):
                return len(mid_steps)
        return 0
    
    # Handle nested paths like 'execution_data.key.nested_key'
    if field_path.startswith("execution_data."):
        parts = field_path.split(".")
        value = row.get("execution_data", {})
        for part in parts[1:]:  # Skip 'execution_data' prefix
            if isinstance(value, dict):
                value = value.get(part)
            else:
                return None
        return value
    
    # Direct field access
    return row.get(field_path)


def create_dataframe_for_plotting(
    rows: List[Dict[str, Any]], selected_fields: List[str], field_paths: Dict[str, str]
) -> pd.DataFrame:
    """Create a pandas DataFrame from the selected data for plotting."""
    # Define standard columns that are always included
    standard_columns = {
        "id": lambda r: r.get("id"),
        "execution_id": lambda r: r.get("n8n_execution_id"),
        "status": lambda r: r.get("status"),
        "company": lambda r: r.get("material_category"),
        "logged_at": lambda r: r.get("logged_at"),
        "report_groups": lambda r: str(r.get("report_groups", [])),
    }
    
    data = []
    for row in rows:
        record = {}
        
        # Add standard columns
        for col_name, col_func in standard_columns.items():
            record[col_name] = col_func(row)
        
        # Add selected fields (avoid duplicates with standard columns)
        for field_display in selected_fields:
            # Skip if this field would create a duplicate column
            # Check if field maps to an existing standard column
            field_path = field_paths.get(field_display, field_display)
            
            # Skip if field_display is already a standard column name
            if field_display in standard_columns:
                continue
            
            # Skip if field is "material_category" and we already have "company"
            if field_display == "material_category":
                continue
            
            value = get_field_value(row, field_path)
            record[field_display] = value
        
        data.append(record)
    
    df = pd.DataFrame(data)
    return df


def plot_field_distribution(df: pd.DataFrame, field: str, plot_type: str = "histogram") -> None:
    """Create a plot for a specific field."""
    st.markdown(f"### Distribution of {field}")
    
    # Filter out None values
    plot_df = df[df[field].notna()]
    
    if len(plot_df) == 0:
        st.warning(f"No data available for field: {field}")
        return
    
    try:
        if plot_type == "histogram":
            fig = px.histogram(
                plot_df,
                x=field,
                title=f"Histogram of {field}",
                labels={field: field},
                color_discrete_sequence=["#636EFA"],
            )
            fig.update_layout(bargap=0.1)
            st.plotly_chart(fig, use_container_width=True)
            
        elif plot_type == "box":
            fig = px.box(
                plot_df,
                y=field,
                title=f"Box Plot of {field}",
                labels={field: field},
                color_discrete_sequence=["#EF553B"],
            )
            st.plotly_chart(fig, use_container_width=True)
            
        elif plot_type == "time_series":
            # Convert logged_at to datetime if not already
            if "logged_at" in plot_df.columns:
                plot_df["logged_at"] = pd.to_datetime(plot_df["logged_at"])
                fig = px.line(
                    plot_df,
                    x="logged_at",
                    y=field,
                    title=f"{field} over Time",
                    labels={"logged_at": "Time", field: field},
                    markers=True,
                )
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.warning("Time series plot requires 'logged_at' field")
                
        elif plot_type == "scatter":
            if "id" in plot_df.columns:
                fig = px.scatter(
                    plot_df,
                    x="id",
                    y=field,
                    color="status" if "status" in plot_df.columns else None,
                    title=f"Scatter Plot of {field}",
                    labels={"id": "Record ID", field: field},
                    hover_data=["execution_id", "company"] if "execution_id" in plot_df.columns else None,
                )
                st.plotly_chart(fig, use_container_width=True)
                
    except Exception as e:
        st.error(f"Error creating plot: {str(e)}")


def plot_comparison(df: pd.DataFrame, fields: List[str]) -> None:
    """Create a comparison plot for multiple fields."""
    st.markdown("### Field Comparison")
    
    if len(fields) < 2:
        st.info("Select at least 2 fields for comparison")
        return
    
    # Filter out rows with any None values in selected fields
    plot_df = df.dropna(subset=fields)
    
    if len(plot_df) == 0:
        st.warning("No data available for comparison")
        return
    
    try:
        # Create a grouped bar chart
        melted_df = plot_df.melt(
            id_vars=["id", "execution_id"],
            value_vars=fields,
            var_name="Field",
            value_name="Value",
        )
        
        fig = px.bar(
            melted_df,
            x="execution_id",
            y="Value",
            color="Field",
            barmode="group",
            title="Field Comparison Across Executions",
            labels={"Value": "Value", "execution_id": "Execution ID"},
        )
        st.plotly_chart(fig, use_container_width=True)
        
    except Exception as e:
        st.error(f"Error creating comparison plot: {str(e)}")


def plot_individual_row_profiles(df: pd.DataFrame, fields: List[str]) -> None:
    """Create line plot for selected individual rows."""
    st.markdown("### Individual Row Profiles")
    
    if len(fields) < 2:
        st.info("Select at least 2 fields to view row profiles")
        return
    
    # Filter out rows with any None values in selected fields
    plot_df = df.dropna(subset=fields).copy()
    
    if len(plot_df) == 0:
        st.warning("No data available")
        return
    
    try:
        # Convert all selected fields to numeric
        numeric_fields = []
        for field in fields:
            try:
                plot_df[field] = pd.to_numeric(plot_df[field])
                numeric_fields.append(field)
            except Exception:
                pass
        
        if len(numeric_fields) < 2:
            st.warning("Need at least 2 numeric fields for profile plot")
            return
        
        # Create selection options
        plot_df["row_label"] = plot_df.apply(
            lambda x: f"ID:{x['id']} | Exec:{x['execution_id']} | {x['company']} ({x['status']})", 
            axis=1
        )
        
        # Multi-select for rows
        selected_rows = st.multiselect(
            "Select rows to compare (max 10 for clarity)",
            options=plot_df["row_label"].tolist(),
            default=plot_df["row_label"].tolist()[:5] if len(plot_df) >= 5 else plot_df["row_label"].tolist(),
            key="individual_row_select",
        )
        
        if not selected_rows:
            st.info("👆 Please select at least one row to display")
            return
        
        # Limit to 10 rows for clarity
        if len(selected_rows) > 10:
            st.warning("⚠️ Showing only first 10 selected rows for clarity")
            selected_rows = selected_rows[:10]
        
        # Filter to selected rows
        selected_df = plot_df[plot_df["row_label"].isin(selected_rows)].copy()
        
        # Create line plot
        fig = go.Figure()
        
        for idx, row in selected_df.iterrows():
            fig.add_trace(go.Scatter(
                x=numeric_fields,
                y=[row[field] for field in numeric_fields],
                mode='lines+markers',
                name=row["row_label"],
                line=dict(width=2),
                marker=dict(size=8),
            ))
        
        fig.update_layout(
            title="Field Value Profiles for Selected Rows",
            xaxis_title="Field",
            yaxis_title="Value",
            hovermode="x unified",
            legend=dict(
                orientation="v",
                yanchor="top",
                y=1,
                xanchor="left",
                x=1.02
            ),
        )
        
        st.plotly_chart(fig, use_container_width=True)
        
        # Show data table for selected rows
        st.markdown("#### Selected Rows Data")
        display_df = selected_df[["id", "execution_id", "status", "company"] + numeric_fields]
        st.dataframe(display_df, use_container_width=True, hide_index=True)
        
    except Exception as e:
        st.error(f"Error creating row profile plot: {str(e)}")
        st.exception(e)


def calculate_correlation_matrix(df: pd.DataFrame, fields: List[str]) -> Optional[pd.DataFrame]:
    """Calculate correlation matrix for selected fields."""
    try:
        # Filter to numeric fields only
        numeric_data = df[fields].apply(pd.to_numeric, errors='coerce')
        correlation_matrix = numeric_data.corr()
        return correlation_matrix
    except Exception:
        return None


def display_statistical_metrics(df: pd.DataFrame, fields: List[str]) -> None:
    """Display statistical metrics including correlation coefficients."""
    st.markdown("### 📊 Statistical Metrics")
    
    # Convert to numeric
    numeric_fields = []
    numeric_data = {}
    for field in fields:
        try:
            numeric_data[field] = pd.to_numeric(df[field], errors='coerce').dropna()
            if len(numeric_data[field]) > 0:
                numeric_fields.append(field)
        except Exception:
            pass
    
    if len(numeric_fields) < 2:
        st.info("Need at least 2 numeric fields for statistical analysis")
        return
    
    # Basic statistics in columns
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("#### 📈 Descriptive Statistics")
        stats_df = pd.DataFrame({
            field: {
                'Count': len(numeric_data[field]),
                'Mean': numeric_data[field].mean(),
                'Median': numeric_data[field].median(),
                'Std Dev': numeric_data[field].std(),
                'Variance': numeric_data[field].var(),
                'Min': numeric_data[field].min(),
                'Max': numeric_data[field].max(),
                'Range': numeric_data[field].max() - numeric_data[field].min(),
                'Q25': numeric_data[field].quantile(0.25),
                'Q75': numeric_data[field].quantile(0.75),
                'IQR': numeric_data[field].quantile(0.75) - numeric_data[field].quantile(0.25),
            }
            for field in numeric_fields
        }).T
        st.dataframe(stats_df.style.format("{:.2f}"), use_container_width=True)
    
    with col2:
        st.markdown("#### 🔗 Correlation Matrix (Pearson)")
        correlation_matrix = calculate_correlation_matrix(df, numeric_fields)
        if correlation_matrix is not None:
            st.dataframe(
                correlation_matrix.style.background_gradient(cmap='RdYlGn', vmin=-1, vmax=1).format("{:.3f}"),
                use_container_width=True
            )
            
            # Calculate covariance matrix
            st.markdown("#### 🔀 Covariance Matrix")
            cov_matrix = df[numeric_fields].apply(pd.to_numeric, errors='coerce').cov()
            st.dataframe(
                cov_matrix.style.background_gradient(cmap='Blues').format("{:.2f}"),
                use_container_width=True
            )
        else:
            st.warning("Could not calculate correlation matrix")
    
    # Correlation heatmap
    if correlation_matrix is not None and len(numeric_fields) > 2:
        st.markdown("#### 🌡️ Correlation Heatmap")
        fig_corr = px.imshow(
            correlation_matrix,
            labels=dict(color="Correlation"),
            x=correlation_matrix.columns,
            y=correlation_matrix.columns,
            color_continuous_scale="RdBu",
            zmin=-1,
            zmax=1,
            aspect="auto",
            title="Correlation Coefficients Between Fields",
            text_auto=".2f",
        )
        st.plotly_chart(fig_corr, use_container_width=True)
    
    # Pairwise correlations (sorted by strength)
    if correlation_matrix is not None:
        st.markdown("#### 🔢 Strongest Correlations")
        
        # Extract unique pairs
        pairs = []
        for i in range(len(correlation_matrix.columns)):
            for j in range(i + 1, len(correlation_matrix.columns)):
                field1 = correlation_matrix.columns[i]
                field2 = correlation_matrix.columns[j]
                corr_value = correlation_matrix.iloc[i, j]
                pairs.append({
                    'Field 1': field1,
                    'Field 2': field2,
                    'Correlation': corr_value,
                    'Abs Correlation': abs(corr_value),
                    'Relationship': 'Strong Positive' if corr_value > 0.7 else 
                                   'Moderate Positive' if corr_value > 0.3 else
                                   'Weak Positive' if corr_value > 0 else
                                   'Strong Negative' if corr_value < -0.7 else
                                   'Moderate Negative' if corr_value < -0.3 else
                                   'Weak Negative'
                })
        
        pairs_df = pd.DataFrame(pairs).sort_values('Abs Correlation', ascending=False)
        st.dataframe(
            pairs_df[['Field 1', 'Field 2', 'Correlation', 'Relationship']],
            use_container_width=True,
            hide_index=True
        )


def plot_per_row_line_chart(df: pd.DataFrame, fields: List[str], sort_by: Optional[str] = None, ascending: bool = True) -> None:
    """Create line plots showing fields as separate lines across executions (like the wildlife population example)."""
    st.markdown("### Fields Over Executions (Line Plot)")
    st.caption("Each line represents a field, showing its values across different executions")
    
    if len(fields) < 2:
        st.info("Select at least 2 fields for line plot")
        return
    
    # Filter out rows with any None values in selected fields
    plot_df = df.dropna(subset=fields).copy()
    
    if len(plot_df) == 0:
        st.warning("No data available for comparison")
        return
    
    try:
        # Sort if requested
        if sort_by and sort_by in plot_df.columns:
            plot_df = plot_df.sort_values(by=sort_by, ascending=ascending)
        
        # Convert all selected fields to numeric
        numeric_fields = []
        for field in fields:
            try:
                plot_df[field] = pd.to_numeric(plot_df[field])
                numeric_fields.append(field)
            except Exception:
                st.warning(f"Field '{field}' is not numeric and will be excluded from line plot")
        
        if len(numeric_fields) < 2:
            st.warning("Need at least 2 numeric fields for line plot")
            return
        
        # Create X-axis labels (execution identifiers)
        plot_df['x_label'] = plot_df.apply(
            lambda x: f"Exec {x['execution_id']}", axis=1
        )
        
        # Create line plot with fields as separate lines
        fig = go.Figure()
        
        for field in numeric_fields:
            fig.add_trace(go.Scatter(
                x=plot_df['x_label'],
                y=plot_df[field],
                mode='lines+markers',
                name=field,
                line=dict(width=2),
                marker=dict(size=6),
                hovertemplate=(
                    f'<b>{field}</b><br>' +
                    'Execution: %{x}<br>' +
                    'Value: %{y:.2f}<br>' +
                    '<extra></extra>'
                ),
            ))
        
        fig.update_layout(
            title="Field Trends Across Executions",
            xaxis_title="Execution",
            yaxis_title="Value",
            hovermode="x unified",
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="right",
                x=1
            ),
            plot_bgcolor='white',
            xaxis=dict(
                showgrid=True,
                gridcolor='lightgray',
            ),
            yaxis=dict(
                showgrid=True,
                gridcolor='lightgray',
            ),
        )
        
        st.plotly_chart(fig, use_container_width=True)
        
        # Show statistical metrics
        st.divider()
        display_statistical_metrics(plot_df, numeric_fields)
        
        # Additional: Heatmap view for better comparison
        st.divider()
        st.markdown("#### 🗺️ Heatmap View")
        st.caption("Color-coded matrix showing field values across executions")
        
        # Create pivot table for heatmap
        heatmap_df = plot_df[["execution_id"] + numeric_fields].set_index("execution_id")
        
        fig_heatmap = px.imshow(
            heatmap_df[numeric_fields].T,
            labels=dict(x="Execution ID", y="Field", color="Value"),
            x=heatmap_df.index,
            y=numeric_fields,
            aspect="auto",
            color_continuous_scale="RdYlGn",
            title="Field Values Heatmap",
        )
        
        fig_heatmap.update_xaxes(side="bottom")
        st.plotly_chart(fig_heatmap, use_container_width=True)
        
    except Exception as e:
        st.error(f"Error creating line plot: {str(e)}")
        st.exception(e)


def display_field_statistics(df: pd.DataFrame, field: str) -> None:
    """Display statistical summary for a field."""
    st.markdown(f"#### Statistics for {field}")
    
    # Filter out None values
    values = df[field].dropna()
    
    if len(values) == 0:
        st.warning(f"No data available for field: {field}")
        return
    
    try:
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("Count", len(values))
        with col2:
            if pd.api.types.is_numeric_dtype(values):
                st.metric("Mean", f"{values.mean():.2f}")
            else:
                st.metric("Unique", values.nunique())
        with col3:
            if pd.api.types.is_numeric_dtype(values):
                st.metric("Median", f"{values.median():.2f}")
            else:
                st.metric("Most Common", values.mode()[0] if len(values.mode()) > 0 else "N/A")
        with col4:
            if pd.api.types.is_numeric_dtype(values):
                st.metric("Std Dev", f"{values.std():.2f}")
            else:
                st.metric("Data Type", "Non-numeric")
                
    except Exception as e:
        st.error(f"Error calculating statistics: {str(e)}")


def main(limit: int, status_filter: str, company_filter: str) -> None:
    """Main analysis tab function."""
    st.title("📊 Data Analysis")
    st.markdown("Analyze execution data from the n8n_report_model_logs table")
    
    try:
        # Fetch data
        with st.spinner("Loading data for analysis..."):
            rows = fetch_analysis_data(limit)
        
        if not rows:
            st.warning("No data found in the database.")
            return
        
        # Apply status filter
        filtered_rows = rows
        if status_filter != "All":
            filtered_rows = [row for row in filtered_rows if row.get("status") == status_filter]
        
        # Apply company filter
        if company_filter:
            filtered_rows = [
                row
                for row in filtered_rows
                if company_filter.lower() in (row.get("material_category") or "").lower()
            ]
        
        # Filter by user groups if user is logged in
        logged_in_user = get_logged_in_user()
        if logged_in_user:
            user_groups_str = logged_in_user.get("user_groups")
            user_groups = []
            if user_groups_str:
                try:
                    user_groups = json.loads(user_groups_str)
                except Exception:
                    try:
                        cleaned = user_groups_str.strip().strip("[]").strip()
                        if cleaned:
                            user_groups = [
                                int(x.strip()) for x in cleaned.split(",") if x.strip().isdigit()
                            ]
                    except Exception:
                        user_groups = []
            
            if user_groups:
                filtered_rows = [
                    row
                    for row in filtered_rows
                    if row.get("report_groups")
                    and any(group in user_groups for group in row.get("report_groups", []))
                ]
            else:
                filtered_rows = []
        
        st.info(f"📈 Analyzing {len(filtered_rows)} of {len(rows)} records")
        
        if not filtered_rows:
            st.warning("No records match the selected filters.")
            return
        
        # Section: Report Group Filter
        st.divider()
        st.subheader("🔍 Filter by Report Group")
        
        # Extract all unique report groups
        all_groups = set()
        for row in filtered_rows:
            groups = row.get("report_groups", [])
            if isinstance(groups, list):
                all_groups.update(groups)
        
        if all_groups:
            sorted_groups = sorted(list(all_groups))
            selected_groups = st.multiselect(
                "Select report groups to include (leave empty to include all)",
                options=sorted_groups,
                default=[],
                key="analysis_report_group_filter",
            )
            
            # Apply report group filter
            if selected_groups:
                filtered_rows = [
                    row
                    for row in filtered_rows
                    if row.get("report_groups")
                    and any(group in selected_groups for group in row.get("report_groups", []))
                ]
                st.info(f"Filtered to {len(filtered_rows)} records with selected report groups")
        else:
            st.info("No report groups found in the data")
        
        if not filtered_rows:
            st.warning("No records match the report group filter.")
            return
        
        # Section: Field Selection
        st.divider()
        st.subheader("📋 Select Fields to Analyze")
        
        # Extract available fields
        available_fields = extract_available_fields(filtered_rows)
        numeric_fields = extract_nested_numeric_fields(filtered_rows)
        
        # Add standard database fields
        standard_fields = {
            "status": "status",
            "material_category": "material_category",
            "logged_at": "logged_at",
        }
        
        # Combine all field options
        all_field_options = {**standard_fields, **numeric_fields}
        
        if not all_field_options:
            st.warning("No analyzable fields found in the data.")
            return
        
        st.write("**Available execution_data fields:**")
        st.write(", ".join(sorted(available_fields)))
        
        # Set default to include multiple fields for comparison
        default_fields = []
        field_list = list(all_field_options.keys())
        if "mid_steps_count" in field_list:
            default_fields.append("mid_steps_count")
        # Add up to 2 more fields for initial comparison
        for field in field_list:
            if field not in default_fields and len(default_fields) < 3:
                default_fields.append(field)
        
        selected_fields = st.multiselect(
            "Select fields to analyze",
            options=field_list,
            default=default_fields,
            key="analysis_field_select",
            help="Select one or more fields to analyze and visualize. Select 2+ for multi-field comparisons.",
        )
        
        if not selected_fields:
            st.info("👆 Please select at least one field to analyze")
            return
        
        # Create DataFrame
        df = create_dataframe_for_plotting(filtered_rows, selected_fields, all_field_options)
        
        # Section: Sorting
        st.divider()
        st.subheader("🔀 Sort Data")
        
        col_sort1, col_sort2 = st.columns([3, 1])
        with col_sort1:
            # Build sortable columns list, avoiding duplicates
            sortable_columns = ["id", "execution_id", "status", "company", "logged_at"]
            for field in selected_fields:
                if field not in sortable_columns and field != "material_category":
                    sortable_columns.append(field)
            available_sort_columns = [col for col in sortable_columns if col in df.columns]
            sort_by = st.selectbox(
                "Sort by field",
                options=["None"] + available_sort_columns,
                index=0,
                key="analysis_sort_by",
            )
        with col_sort2:
            sort_order = st.radio(
                "Order",
                options=["Ascending", "Descending"],
                index=0,
                key="analysis_sort_order",
                horizontal=True,
            )
        
        # Apply sorting
        if sort_by != "None" and sort_by in df.columns:
            ascending = sort_order == "Ascending"
            df = df.sort_values(by=sort_by, ascending=ascending)
            st.success(f"✅ Data sorted by '{sort_by}' ({sort_order})")
        
        # Section: Data Preview
        st.divider()
        st.subheader("📊 Data Preview")
        
        # Show summary statistics
        st.markdown("### Summary Statistics")
        # Build display columns list, avoiding duplicates
        display_columns = ["id", "execution_id", "status", "company"]
        for field in selected_fields:
            if field not in display_columns and field != "material_category":
                display_columns.append(field)
        available_display_columns = [col for col in display_columns if col in df.columns]
        st.dataframe(df[available_display_columns].head(20), use_container_width=True)
        
        # Section: Visualizations
        st.divider()
        st.subheader("📈 Data Visualizations")
        
        # Plot type selection
        plot_type = st.selectbox(
            "Select visualization type",
            options=["histogram", "box", "time_series", "scatter"],
            format_func=lambda x: {
                "histogram": "📊 Histogram",
                "box": "📦 Box Plot",
                "time_series": "📈 Time Series",
                "scatter": "🔵 Scatter Plot",
            }[x],
            key="analysis_plot_type",
        )
        
        # Create individual plots for each field
        for field in selected_fields:
            with st.expander(f"**{field}** Analysis", expanded=True):
                # Show statistics
                display_field_statistics(df, field)
                
                # Show plot
                plot_field_distribution(df, field, plot_type)
        
        # Comparison plots if multiple fields selected
        print("selected_fields", selected_fields)
        if len(selected_fields) >= 2:
            st.divider()
            st.subheader("🔗 Multi-Field Comparisons")
            st.caption(f"Comparing {len(selected_fields)} fields: {', '.join(selected_fields)}")
            
            # Tab for different comparison views
            comp_tabs = st.tabs([
                "📈 Line Plot (Fields as Lines)", 
                "📊 Grouped Bar Chart", 
                "🎯 Compare Individual Rows"
            ])
            
            with comp_tabs[0]:
                # Get sort settings for line plot
                sort_setting = sort_by if sort_by != "None" else None
                ascending_setting = sort_order == "Ascending"
                plot_per_row_line_chart(df, selected_fields, sort_setting, ascending_setting)
            
            with comp_tabs[1]:
                plot_comparison(df, selected_fields)
            
            with comp_tabs[2]:
                plot_individual_row_profiles(df, selected_fields)
        else:
            st.divider()
            st.info("💡 **Tip**: Select 2 or more fields above to unlock multi-field comparison visualizations (line plots, correlations, etc.)")
        
        # Section: Raw Data Download
        st.divider()
        st.subheader("💾 Export Data")
        
        csv = df.to_csv(index=False)
        st.download_button(
            label="📥 Download CSV",
            data=csv,
            file_name="n8n_report_analysis.csv",
            mime="text/csv",
            use_container_width=True,
        )
        
    except Exception as e:
        st.error(f"Error in analysis: {str(e)}")
        st.exception(e)


if __name__ == "__main__":
    main(limit=200, status_filter="All", company_filter="")
