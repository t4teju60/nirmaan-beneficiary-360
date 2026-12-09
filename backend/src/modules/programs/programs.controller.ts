import {
  BadRequestException, Body, Controller, Delete, Get, NotFoundException,
  Param, Patch, Post, UseGuards,
} from '@nestjs/common';
import { JwtAuthGuard, RolesGuard, Roles } from '../../common/auth';
import { PrismaService } from '../../prisma.service';

@UseGuards(JwtAuthGuard)
@Controller('programs')
export class ProgramsController {
  constructor(private db: PrismaService) {}

  @Get()
  list() {
    return this.db.program.findMany({
      include: { _count: { select: { enrollments: true, eligibilityRules: true } } },
      orderBy: [{ sortOrder: 'asc' }, { name: 'asc' }],
    });
  }

  @Post()
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async create(@Body() body: { code: string; name: string; category: string; description: string; sortOrder?: number }) {
    const code = String(body.code ?? '').trim().toUpperCase().replace(/[^A-Z0-9_]/g, '_');
    if (!code || !body.name?.trim() || !body.category?.trim()) throw new BadRequestException('Code, name and category are required');
    if (await this.db.program.findUnique({ where: { code } })) throw new BadRequestException('A program with this code already exists');
    return this.db.program.create({ data: { code, name: body.name.trim(), category: body.category.trim(), description: body.description ?? '', sortOrder: Number(body.sortOrder ?? 0) } });
  }

  @Patch(':id')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async update(@Param('id') id: string, @Body() body: { name?: string; category?: string; description?: string; sortOrder?: number; isActive?: boolean }) {
    const exists = await this.db.program.findUnique({ where: { id } });
    if (!exists) throw new NotFoundException('Program not found');
    return this.db.program.update({ where: { id }, data: {
      ...(body.name !== undefined ? { name: body.name.trim() } : {}),
      ...(body.category !== undefined ? { category: body.category.trim() } : {}),
      ...(body.description !== undefined ? { description: body.description } : {}),
      ...(body.sortOrder !== undefined ? { sortOrder: Number(body.sortOrder) } : {}),
      ...(body.isActive !== undefined ? { isActive: body.isActive } : {}),
    } });
  }

  @Delete(':id')
  @UseGuards(JwtAuthGuard, RolesGuard)
  @Roles('CENTRAL_ADMIN', 'PROGRAM_MANAGER')
  async remove(@Param('id') id: string) {
    const program = await this.db.program.findUnique({ where: { id }, include: { _count: { select: { enrollments: true, recommendations: true } } } });
    if (!program) throw new NotFoundException('Program not found');
    // Preserve historical beneficiary journeys: archive programs already referenced by activity.
    if (program._count.enrollments || program._count.recommendations) {
      return this.db.program.update({ where: { id }, data: { isActive: false } });
    }
    await this.db.program.delete({ where: { id } });
    return { deleted: true, id };
  }
}
