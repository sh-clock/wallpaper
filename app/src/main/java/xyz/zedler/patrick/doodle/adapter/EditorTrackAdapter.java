/*
 * This file is part of Doodle Android.
 *
 * Doodle Android is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * Doodle Android is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with Doodle Android. If not, see <http://www.gnu.org/licenses/>.
 *
 * Copyright (c) 2019-2025 by Patrick Zedler
 */

package xyz.zedler.patrick.doodle.adapter;

import android.annotation.SuppressLint;
import android.content.Context;
import android.view.LayoutInflater;
import android.view.ViewGroup;
import androidx.annotation.NonNull;
import androidx.recyclerview.widget.RecyclerView;
import java.util.List;
import xyz.zedler.patrick.doodle.R;
import xyz.zedler.patrick.doodle.databinding.RowEditorTrackBinding;
import xyz.zedler.patrick.doodle.util.CamtrackDoc;
import xyz.zedler.patrick.doodle.util.CamtrackMath;
import xyz.zedler.patrick.doodle.util.ResUtil;
import xyz.zedler.patrick.doodle.util.ViewUtil;

/**
 * v9.7 (Camtrack native editor): the track list of the active model —
 * the mobile replica of the v13 editor's track list (type · duration ·
 * speed badges, the per-track weather chip, enable switch, per-row play)
 * with MD3 drag-reordering (the ItemTouchHelper drag handle).
 */
public class EditorTrackAdapter
    extends RecyclerView.Adapter<EditorTrackAdapter.ViewHolder> {

  public interface TrackAdapterListener {
    void onTrackClick(CamtrackDoc.Track track, int position);
    void onTrackPlay(CamtrackDoc.Track track, int position);
    void onTrackEnabled(CamtrackDoc.Track track, boolean enabled);
    void onTrackMoved(int from, int to);
    /** starts an ItemTouchHelper drag for the row's drag handle */
    void onDragHandleRequested(RecyclerView.ViewHolder viewHolder);
  }

  private List<CamtrackDoc.Track> tracks;
  private CamtrackDoc.Model model;
  private final TrackAdapterListener listener;
  private String selectedTrackId;

  public EditorTrackAdapter(
      CamtrackDoc.Model model, TrackAdapterListener listener) {
    this.model = model;
    this.tracks = model.tracks;
    this.listener = listener;
  }

  /** the ACTIVE MODEL changed (the models page): rebind to its tracks */
  @SuppressLint("NotifyDataSetChanged")
  public void swapModel(CamtrackDoc.Model newModel) {
    this.model = newModel;
    // v48 WAJ-2: rebind the LIST too — `tracks` is captured once at
    // construction, so without this the TRACKS page kept listing (and
    // drag-reordering) the PREVIOUS model's tracks
    this.tracks = newModel.tracks;
    notifyDataSetChanged();
  }

  @SuppressLint("NotifyDataSetChanged")
  public void setSelected(String trackId) {
    this.selectedTrackId = trackId;
    notifyDataSetChanged();
  }

  @SuppressLint("NotifyDataSetChanged")
  public void reload() {
    notifyDataSetChanged();
  }

  /** the list moved (drag) — notify in place */
  public void moved(int from, int to) {
    notifyItemMoved(from, to);
  }

  @NonNull
  @Override
  public ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
    return new ViewHolder(
        RowEditorTrackBinding.inflate(
            LayoutInflater.from(parent.getContext()), parent, false)
    );
  }

  @Override
  public void onBindViewHolder(@NonNull ViewHolder holder, int position) {
    Context context = holder.binding.getRoot().getContext();
    CamtrackDoc.Track track = tracks.get(position);

    boolean selected = track.id.equals(selectedTrackId);
    holder.binding.textEditorTrackName.setText(
        track.name == null || track.name.isEmpty() ? "(unnamed)" : track.name);
    holder.binding.textEditorTrackSub.setText(subLine(track));
    holder.binding.textEditorTrackWeather.setText(weatherChip(track));

    int colorSelected = ResUtil.getColor(context, R.attr.colorOnSecondaryContainer);
    int colorNormal = ResUtil.getColor(context, R.attr.colorOnSurface);
    int colorSub = ResUtil.getColor(context, R.attr.colorOnSurfaceVariant);
    holder.binding.textEditorTrackName.setTextColor(
        selected ? colorSelected : colorNormal);
    holder.binding.textEditorTrackSub.setTextColor(
        selected ? colorSelected : colorSub);
    if (selected) {
      holder.binding.linearEditorTrackContainer.setBackground(
          ViewUtil.getBgListItemSelected(context));
    } else {
      holder.binding.linearEditorTrackContainer.setBackground(
          ViewUtil.getRippleBgListItemSurface(context));
    }
    // disabled tracks dim
    holder.binding.linearEditorTrackContainer.setAlpha(
        track.enabled ? 1f : 0.45f);

    holder.binding.switchEditorTrackEnabled.setChecked(track.enabled);
    holder.binding.switchEditorTrackEnabled.setOnCheckedChangeListener(
        (v, checked) -> {
          if (listener != null) {
            listener.onTrackEnabled(track, checked);
          }
        });
    holder.binding.imageEditorTrackPlay.setOnClickListener(
        v -> {
          if (listener != null) {
            listener.onTrackPlay(track, holder.getAdapterPosition());
          }
        });
    holder.binding.imageEditorTrackDrag.setOnClickListener(v -> {
      if (listener != null) {
        listener.onDragHandleRequested(holder);
      }
    });
    holder.binding.linearEditorTrackContainer.setOnClickListener(
        v -> {
          if (listener != null) {
            listener.onTrackClick(track, holder.getAdapterPosition());
          }
        });
  }

  @Override
  public int getItemCount() {
    return tracks.size();
  }

  /** the v13 renderTrackList sub line: TYPE · dur · speed · geometry */
  private String subLine(CamtrackDoc.Track tr) {
    StringBuilder sb = new StringBuilder();

    /* JS toUpperCase() is locale-invariant; Java's no-arg form follows
     * the default locale (tr/az render "FİXED") — the ROOT form
     * matches the reference and the file's own fmt convention (W232-C)  */
    sb.append(tr.type.toUpperCase(java.util.Locale.ROOT));
    /* durText (camtrack.html:8316) rides EVERY row: !isFinite -> "inf",
     * <= 0 -> "static", else toFixed(1) + " s" — the old form dropped the
     * static segment entirely, printed the infinity as a glyph and
     * switched to %.0f at >= 100 s (W232-C).                             */
    sb.append(" · ").append(durationText(CamtrackMath.cycleDuration(tr)));

    switch (tr.type) {
      case CamtrackDoc.TYPE_LINE:
        /* the reference's line row carries the speed only — the pts count
         * is the curve/polyline rows' own segment (renderTrackList,
         * camtrack.html:20565-20566; W232-C: the old grouping appended
         * pts to a line row whenever points were non-null).            */
        sb.append(" · ").append(num(tr.speedMS)).append(" m/s");
        break;
      case CamtrackDoc.TYPE_CURVE:
      case CamtrackDoc.TYPE_POLYLINE:
        sb.append(" · ").append(num(tr.speedMS)).append(" m/s");
        if (tr.points != null) {
          sb.append(" · ").append(tr.points.size()).append(" pts");
        }
        break;
      case CamtrackDoc.TYPE_ZIGZAG:
        sb.append(" · ").append(num(tr.speedMS)).append(" m/s · ")
            .append(tr.lanes).append(" lanes · ")
            .append(r4(tr.sizeX)).append("×").append(r4(tr.sizeZ)).append(" m");
        break;
      case CamtrackDoc.TYPE_CIRCLE:
        sb.append(" · ").append(num(tr.speedDegS)).append("°/s");
        if (tr.arcBounds && tr.arcMaxDeg > tr.arcMinDeg) {
          sb.append(" · arc ").append(num(tr.arcMinDeg))
              .append("…").append(num(tr.arcMaxDeg)).append("°");
        } else {
          sb.append(" · r").append(num(tr.radiusX));
          if (tr.radiusZ != tr.radiusX) {
            sb.append("×").append(num(tr.radiusZ));
          }
        }
        break;
      case CamtrackDoc.TYPE_SPIRAL:
        sb.append(" · ").append(num(tr.speedDegS)).append("°/s · ")
            .append(num(Math.abs(tr.turns))).append(" turns · r ")
            .append(num(tr.radiusStart)).append("→").append(num(tr.radiusEnd));
        break;
      case CamtrackDoc.TYPE_FIGURE8:
        sb.append(" · ").append(num(tr.speedDegS)).append("°/s · ")
            .append(r4(tr.semiX)).append("×").append(r4(tr.semiZ)).append(" m");
        break;
      default:
        /* the fixed row (renderTrackList's else, camtrack.html:20582-
         * 20583): yaw shows the BOUNDS range when bounded (max > min),
         * else the abs speed (|| 0); the pitch segment only when the
         * speed is non-zero — the bounds range or the speed (W232-C:
         * the old form always showed the yaw speed, never pitch).      */
        sb.append(" · yaw ");
        if (tr.yawBounds && tr.yawMaxDeg > tr.yawMinDeg) {
          sb.append(num(tr.yawMinDeg)).append("…").append(num(tr.yawMaxDeg)).append("°");
        } else {
          double yaw = Math.abs(tr.yawSpeedDegS);
          sb.append(num(yaw == 0.0 || Double.isNaN(yaw) ? 0.0 : yaw)).append("°/s");
        }
        if (tr.pitchSpeedDegS != 0.0 && !Double.isNaN(tr.pitchSpeedDegS)) {
          sb.append(" · pitch ");
          if (tr.pitchBounds) {
            sb.append(num(tr.pitchMinDeg)).append("…").append(num(tr.pitchMaxDeg)).append("°");
          } else {
            sb.append(num(tr.pitchSpeedDegS)).append("°/s");
          }
        }
        break;
    }
    return sb.toString();
  }

  /** the weather chip: the track's own weather or the model default */
  private String weatherChip(CamtrackDoc.Track tr) {
    int own = tr.weatherTarget != null ? tr.weatherTarget : modelWeather();
    /* the badge law (renderTrackList, camtrack.html:20594): the inherited
     * weather is marked with the literal " (default)" — not a glyph
     * (W232-C: the old " \u2304" caret read as a dropdown affordance)   */
    return weatherName(own) + (tr.weatherTarget != null ? "" : " (default)");
  }

  private int modelWeather() {
    /* V53 (W58 F2): the same rule as the editor page — absent -> -1 =
     * un-authored (camtrack.html:5496/:5866), NOT the old 2 */
    return CamtrackDoc.modelWeatherDefault(model != null ? model.env : null);
  }

  private static String weatherName(int w) {
    /* V53 (W58 F2): weatherName(-1), camtrack.html:5558-5566 — a DISTINCT
     * label, never "none" (that is the EXPLICIT D0B18(0) weather-off).
     * The old fall-through rendered an authored -1 as "snow w-2". */
    if (w < 0) {
      return "un-authored (boot recipe)";
    }
    if (w == 0) {
      /* the TRACK LIST badge's own 0 label (camtrack.html:20593) — the
       * props panel's weatherName (:5561) spells 0 "none"; the badge does
       * not (W232-C: the old hybrid matched neither reference surface)  */
      return "no weather";
    }
    if (w < 5) {
      return "snow w" + (w - 1);
    }
    return "rain w" + (w - 5);
  }

  /** durText (camtrack.html:8316): !isFinite -> "inf", <= 0 -> "static",
   *  else the one-decimal form at every magnitude (toFixed(1))          */
  private static String durationText(double t) {
    if (!Double.isFinite(t)) {
      return "inf";
    }
    if (t <= 0) {
      return "static";
    }
    return String.format(java.util.Locale.ROOT, "%.1f s", t);
  }

  /** the reference interpolates raw JS numbers (minimal digits) —
   *  BigDecimal.valueOf carries Double.toString's canonical digits and
   *  stripTrailingZeros drops the trailing zeros the JS never prints
   *  (W232-C: the old fixed-decimal forms padded "2.0 m/s" against the
   *  twin's "2 m/s", and fmt0's %.0f rounded an authored 45.5 arc to 46) */
  private static String num(double v) {
    if (!Double.isFinite(v)) {
      return String.valueOf(v);
    }
    return java.math.BigDecimal.valueOf(v).stripTrailingZeros().toPlainString();
  }

  /** r4 (camtrack.html:7516): Math.round(v * 10000) / 10000, minimal digits */
  private static String r4(double v) {
    if (!Double.isFinite(v)) {
      return String.valueOf(v);
    }
    return num(Math.round(v * 10000.0) / 10000.0);
  }

  static class ViewHolder extends RecyclerView.ViewHolder {

    final RowEditorTrackBinding binding;

    ViewHolder(RowEditorTrackBinding binding) {
      super(binding.getRoot());
      this.binding = binding;
    }
  }
}
